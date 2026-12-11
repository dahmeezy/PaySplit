"""Payouts to beneficiaries through Paystack transfers.

How a beneficiary is never paid twice:
1. One split line can create only one transfer (UNIQUE split_line_id), with one
   fixed reference. Paystack refuses a second transfer with the same reference.
2. Before calling Paystack, the transfer is moved from "queued" to "processing"
   and that is committed. Only a "queued" transfer is ever sent, so two workers
   cannot both send it.
3. If we do not know what happened (timeout, Paystack error), the transfer stays
   "processing". Later we ASK Paystack (verify by reference) instead of sending
   again. It is only re-queued if Paystack says it has never seen that reference.
4. Finishing a transfer (success or failure) happens once: a transfer that is
   already final is left alone, and the ledger references are unique.

Money: the split moved the amount from the salary account to "payouts in
transit". On success it leaves to the beneficiary (external account). On
failure it is refunded to the salary account and the user is notified.
"""
import logging
import uuid

from app.core.config import PAYSTACK_TRANSFERS_SIMULATED
from app.core.database import get_connection
from app.engine.split import overall_status
from app.ledger.service import EXTERNAL_ACCOUNT_ID, PAYOUTS_IN_TRANSIT_ACCOUNT_ID, post_transaction
from app.modules.notifications.service import notify_transfer_failed
from app.payments import paystack

logger = logging.getLogger(__name__)

SIMULATED_CODE = "simulated"
FINAL = ("successful", "failed")


def queue_transfer(conn, user_id, split_line_id, beneficiary_id, amount) -> str:
    """Called inside the split transaction. The transfer is sent after it commits."""
    reference = "psplit_" + uuid.uuid4().hex  # Paystack: lowercase letters, digits, _ ; 16-50 chars
    conn.execute(
        "INSERT INTO transfers (user_id, split_line_id, beneficiary_id, amount, reference) "
        "VALUES (%s, %s, %s, %s, %s)",
        (user_id, split_line_id, beneficiary_id, amount, reference),
    )
    return reference


def finish_transfer(conn, transfer_id, result, reason=None) -> bool:
    """Record the final result and move the money. Returns False (and changes
    nothing) if the transfer was already final."""
    row = conn.execute(
        "SELECT t.status, t.amount, t.split_line_id, s.ledger_account_id "
        "FROM transfers t JOIN salary_accounts s ON s.user_id = t.user_id "
        "WHERE t.id = %s FOR UPDATE OF t",
        (transfer_id,),
    ).fetchone()
    if row is None or row[0] in FINAL:
        return False
    _, amount, line_id, salary_ledger_id = row

    if result == "successful":
        post_transaction(
            conn, f"transfer:{transfer_id}:paid", "Transfer to beneficiary",
            [(PAYOUTS_IN_TRANSIT_ACCOUNT_ID, -amount), (EXTERNAL_ACCOUNT_ID, amount)],
        )
        line_status, line_reason = "successful", None
    else:
        post_transaction(
            conn, f"transfer:{transfer_id}:refund", "Refund: transfer to beneficiary failed",
            [(PAYOUTS_IN_TRANSIT_ACCOUNT_ID, -amount), (salary_ledger_id, amount)],
        )
        line_status, line_reason = "failed", "transfer_failed"

    conn.execute(
        "UPDATE transfers SET status = %s, failure_reason = %s, updated_at = now() WHERE id = %s",
        (result, reason, transfer_id),
    )
    run_id = conn.execute(
        "UPDATE split_run_lines SET status = %s, reason = %s WHERE id = %s RETURNING run_id",
        (line_status, line_reason, line_id),
    ).fetchone()[0]
    statuses = [r[0] for r in conn.execute(
        "SELECT status FROM split_run_lines WHERE run_id = %s", (run_id,)
    ).fetchall()]
    conn.execute("UPDATE split_runs SET status = %s WHERE id = %s", (overall_status(statuses), run_id))
    return True


def _apply(transfer_id, result, reason=None, transfer_code=None) -> str:
    """Save what Paystack told us. Notifies the user after a failure is committed."""
    with get_connection() as conn:
        if transfer_code:
            conn.execute(
                "UPDATE transfers SET provider_transfer_code = %s, updated_at = now() WHERE id = %s",
                (transfer_code, transfer_id),
            )
        changed = result in FINAL and finish_transfer(conn, transfer_id, result, reason)
    if changed and result == "failed":
        _notify_failed(transfer_id)
    return result


def _notify_failed(transfer_id):
    try:
        with get_connection() as conn:
            user_id, name, amount, reason = conn.execute(
                "SELECT t.user_id, b.name, t.amount, t.failure_reason FROM transfers t "
                "JOIN beneficiaries b ON b.id = t.beneficiary_id WHERE t.id = %s",
                (transfer_id,),
            ).fetchone()
    except Exception:
        logger.exception("Could not load transfer %s for notification", transfer_id)
        return
    notify_transfer_failed(str(user_id), name, amount, reason)


def _check_with_paystack(transfer_id, reference, rejected_message=None) -> str:
    """Ask Paystack what happened to this reference, and act on the answer."""
    code, data = paystack.verify_transfer(reference)
    if code is None or code >= 500:
        return "processing"  # still unknown: try again later
    if data.get("status") and data.get("data"):
        found = data["data"]
        result = paystack.outcome(found.get("status"))
        return _apply(transfer_id, result, f"paystack_{found.get('status')}", found.get("transfer_code"))
    # Paystack has no transfer with this reference.
    if rejected_message is not None:
        return _apply(transfer_id, "failed", f"rejected: {rejected_message}"[:200])
    # It never reached Paystack, so it is safe to send again with the same reference.
    with get_connection() as conn:
        conn.execute(
            "UPDATE transfers SET status = 'queued', updated_at = now() "
            "WHERE id = %s AND status = 'processing'",
            (transfer_id,),
        )
    return "queued"


def send_transfer(transfer_id) -> str:
    """Send one queued transfer. Returns its status afterwards."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT t.status, t.amount, t.reference, b.id, b.name, b.account_number, b.bank_code, "
            "b.paystack_recipient_code, u.kyc_status FROM transfers t "
            "JOIN beneficiaries b ON b.id = t.beneficiary_id JOIN users u ON u.id = t.user_id "
            "WHERE t.id = %s FOR UPDATE OF t",
            (transfer_id,),
        ).fetchone()
        if row is None:
            return "not_found"
        status, amount, reference, beneficiary_id, name, account_number, bank_code, recipient_code, kyc = row
        if status != "queued":
            return status
        if kyc != "approved":
            return "queued"  # disbursement is blocked until KYC is approved
        conn.execute(
            "UPDATE transfers SET status = 'processing', attempts = attempts + 1, updated_at = now() "
            "WHERE id = %s",
            (transfer_id,),
        )
    # Committed: from here on nobody else can send this transfer.

    if PAYSTACK_TRANSFERS_SIMULATED:
        # Waits for a signed transfer.success / transfer.failed webhook.
        return _apply(transfer_id, "processing", transfer_code=SIMULATED_CODE)

    if not recipient_code:
        code, data = paystack.create_recipient(name, account_number, bank_code)
        if code is None or code >= 500:
            return "processing"  # no money was sent; checked again later
        if not data.get("status"):
            return _apply(transfer_id, "failed", f"recipient_rejected: {data.get('message', '')}"[:200])
        recipient_code = data["data"]["recipient_code"]
        with get_connection() as conn:
            conn.execute(
                "UPDATE beneficiaries SET paystack_recipient_code = %s WHERE id = %s",
                (recipient_code, beneficiary_id),
            )

    code, data = paystack.initiate_transfer(amount, recipient_code, reference, "PaySplit salary split")
    if code is None or code >= 500:
        return "processing"  # unknown: checked with Paystack later, never blindly resent
    if data.get("status") and data.get("data"):
        sent = data["data"]
        result = paystack.outcome(sent.get("status"))
        return _apply(transfer_id, result, f"paystack_{sent.get('status')}", sent.get("transfer_code"))
    # Rejected. If an earlier attempt already created it, use that result.
    return _check_with_paystack(transfer_id, reference, rejected_message=data.get("message", ""))


def send_queued_transfers(run_id=None) -> dict:
    """Send every queued transfer (only those of one split if run_id is given)."""
    with get_connection() as conn:
        if run_id:
            rows = conn.execute(
                "SELECT t.id FROM transfers t JOIN split_run_lines l ON l.id = t.split_line_id "
                "WHERE l.run_id = %s AND t.status = 'queued'",
                (run_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id FROM transfers WHERE status = 'queued' ORDER BY created_at"
            ).fetchall()
    results = {}
    for (transfer_id,) in rows:
        try:
            result = send_transfer(transfer_id)
        except Exception:
            logger.exception("Transfer %s could not be sent", transfer_id)
            result = "error"
        results[result] = results.get(result, 0) + 1
    return results


def check_stuck_transfers(older_than_minutes=10) -> dict:
    """For transfers with no final answer after a while, ask Paystack."""
    if PAYSTACK_TRANSFERS_SIMULATED:
        return {}
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, reference FROM transfers WHERE status = 'processing' "
            "AND provider_transfer_code IS DISTINCT FROM %s "
            "AND updated_at <= now() - make_interval(mins => %s)",
            (SIMULATED_CODE, older_than_minutes),
        ).fetchall()
    results = {}
    for transfer_id, reference in rows:
        try:
            result = _check_with_paystack(transfer_id, reference)
        except Exception:
            logger.exception("Transfer %s could not be checked", transfer_id)
            result = "error"
        results[result] = results.get(result, 0) + 1
    return results


def handle_transfer_event(event: str, reference: str) -> str:
    """Paystack webhook: transfer.success, transfer.failed or transfer.reversed."""
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM transfers WHERE reference = %s", (reference,)).fetchone()
    if row is None:
        return "unknown_transfer"
    if event == "transfer.success":
        return _apply(row[0], "successful")
    return _apply(row[0], "failed", event.removeprefix("transfer."))

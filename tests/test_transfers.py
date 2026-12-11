import contextlib
import hashlib
import hmac
import json
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

import app.modules.notifications.service as notifications
import app.modules.transfers.service as transfers
from app.core.config import DATABASE_URL, PAYSTACK_SECRET_KEY
from app.ledger.service import get_balance
from app.main import app
from app.modules.salary.service import get_or_create_salary_account, record_pay_in
from app.modules.splits.service import run_split

ANSWERS = {
    "recipient_ok": (201, {"status": True, "data": {"recipient_code": "RCP_test"}}),
    "sent_success": (200, {"status": True, "data": {"status": "success", "transfer_code": "TRF_1"}}),
    "sent_pending": (200, {"status": True, "data": {"status": "pending", "transfer_code": "TRF_1"}}),
    "not_found": (404, {"status": False, "message": "Transfer not found"}),
    "unreachable": (None, {}),
}


class FakePaystack:
    """Stands in for app.payments.paystack and records every call."""

    def __init__(self, recipient="recipient_ok", transfer="sent_success", verify="not_found"):
        self.answers = {"recipient": recipient, "transfer": transfer, "verify": verify}
        self.calls = []

    def create_recipient(self, *args):
        self.calls.append("recipient")
        return ANSWERS[self.answers["recipient"]] if isinstance(self.answers["recipient"], str) else self.answers["recipient"]

    def initiate_transfer(self, *args):
        self.calls.append("transfer")
        return ANSWERS[self.answers["transfer"]] if isinstance(self.answers["transfer"], str) else self.answers["transfer"]

    def verify_transfer(self, *args):
        self.calls.append("verify")
        return ANSWERS[self.answers["verify"]] if isinstance(self.answers["verify"], str) else self.answers["verify"]

    @staticmethod
    def outcome(status):
        from app.payments.paystack import outcome
        return outcome(status)


@pytest.fixture
def conn(monkeypatch):
    connection = psycopg.connect(DATABASE_URL)
    for module in (transfers, notifications):
        monkeypatch.setattr(module, "get_connection", lambda: contextlib.nullcontext(connection))
    monkeypatch.setattr(transfers, "PAYSTACK_TRANSFERS_SIMULATED", False)
    yield connection
    connection.rollback()
    connection.close()


def use_paystack(monkeypatch, **answers):
    fake = FakePaystack(**answers)
    monkeypatch.setattr(transfers, "paystack", fake)
    return fake


@pytest.fixture
def split(conn):
    """An approved user whose salary of 1,000 naira was split: 400 naira to a beneficiary."""
    user_id = str(conn.execute(
        "INSERT INTO users (email, password_hash, kyc_status) VALUES (%s, 'x', 'approved') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])
    account = get_or_create_salary_account(conn, user_id)
    _, pay_in_id, _ = record_pay_in(conn, account[1], f"ref-{uuid.uuid4()}", 100_000, "NGN")
    beneficiary_id = conn.execute(
        "INSERT INTO beneficiaries (user_id, name, bank_code, account_number) "
        "VALUES (%s, 'Mum', '058', '0123456789') RETURNING id",
        (user_id,),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO split_rules (user_id, label, kind, value, priority, beneficiary_id) "
        "VALUES (%s, 'Mum', 'fixed', 40000, 1, %s)",
        (user_id, beneficiary_id),
    )
    run_id = run_split(conn, user_id, pay_in_id, "manual")
    transfer_id, reference = conn.execute(
        "SELECT t.id, t.reference FROM transfers t JOIN split_run_lines l ON l.id = t.split_line_id "
        "WHERE l.run_id = %s",
        (run_id,),
    ).fetchone()
    return {"user_id": user_id, "salary_ledger": account[4], "run_id": run_id,
            "transfer_id": transfer_id, "reference": reference}


def state(conn, split):
    transfer = conn.execute(
        "SELECT status FROM transfers WHERE id = %s", (split["transfer_id"],)
    ).fetchone()[0]
    line = conn.execute(
        "SELECT l.status FROM split_run_lines l JOIN transfers t ON t.split_line_id = l.id WHERE t.id = %s",
        (split["transfer_id"],),
    ).fetchone()[0]
    run = conn.execute("SELECT status FROM split_runs WHERE id = %s", (split["run_id"],)).fetchone()[0]
    return transfer, line, run


def ledger_count(conn, reference):
    return conn.execute(
        "SELECT COUNT(*) FROM ledger_transactions WHERE reference = %s", (reference,)
    ).fetchone()[0]


def test_split_queues_one_transfer(conn, split):
    assert state(conn, split) == ("queued", "pending", "pending")
    assert split["reference"].startswith("psplit_") and 16 <= len(split["reference"]) <= 50


def test_successful_transfer(conn, split, monkeypatch):
    fake = use_paystack(monkeypatch)
    assert transfers.send_transfer(split["transfer_id"]) == "successful"
    assert state(conn, split) == ("successful", "successful", "successful")
    assert ledger_count(conn, f"transfer:{split['transfer_id']}:paid") == 1
    assert get_balance(conn, split["salary_ledger"]) == 60_000
    # Sending again does nothing: it is no longer queued.
    assert transfers.send_transfer(split["transfer_id"]) == "successful"
    assert fake.calls.count("transfer") == 1


def test_pending_then_webhook_success_finishes_once(conn, split, monkeypatch):
    use_paystack(monkeypatch, transfer="sent_pending")
    assert transfers.send_transfer(split["transfer_id"]) == "processing"
    assert state(conn, split) == ("processing", "pending", "pending")

    transfers.handle_transfer_event("transfer.success", split["reference"])
    transfers.handle_transfer_event("transfer.success", split["reference"])  # Paystack retries
    assert state(conn, split) == ("successful", "successful", "successful")
    assert ledger_count(conn, f"transfer:{split['transfer_id']}:paid") == 1


def test_failed_transfer_is_refunded_and_notified(conn, split, monkeypatch, sent_emails):
    use_paystack(monkeypatch, transfer="sent_pending")
    transfers.send_transfer(split["transfer_id"])
    transfers.handle_transfer_event("transfer.failed", split["reference"])

    assert state(conn, split) == ("failed", "failed", "failed")
    # The 400 naira is back in the salary account.
    assert get_balance(conn, split["salary_ledger"]) == 100_000
    assert ledger_count(conn, f"transfer:{split['transfer_id']}:refund") == 1
    assert [e["subject"] for e in sent_emails] == ["A transfer from your split failed"]
    # A late success event cannot pay out a transfer that was already refunded.
    transfers.handle_transfer_event("transfer.success", split["reference"])
    assert ledger_count(conn, f"transfer:{split['transfer_id']}:paid") == 0


def test_recipient_rejected_fails_and_refunds(conn, split, monkeypatch):
    fake = use_paystack(monkeypatch, recipient=(403, {"status": False, "message": "Cannot transfer"}))
    assert transfers.send_transfer(split["transfer_id"]) == "failed"
    assert "transfer" not in fake.calls
    assert get_balance(conn, split["salary_ledger"]) == 100_000


def test_timeout_is_checked_not_resent(conn, split, monkeypatch):
    fake = use_paystack(monkeypatch, transfer="unreachable", verify="sent_success")
    assert transfers.send_transfer(split["transfer_id"]) == "processing"
    # Later, the stuck transfer is checked with Paystack, which says it went through.
    transfers.check_stuck_transfers(older_than_minutes=0)
    assert state(conn, split)[0] == "successful"
    assert fake.calls.count("transfer") == 1


def test_timeout_never_reached_paystack_is_requeued(conn, split, monkeypatch):
    use_paystack(monkeypatch, transfer="unreachable", verify="not_found")
    transfers.send_transfer(split["transfer_id"])
    transfers.check_stuck_transfers(older_than_minutes=0)
    assert state(conn, split)[0] == "queued"


def test_duplicate_reference_uses_existing_transfer(conn, split, monkeypatch):
    use_paystack(
        monkeypatch,
        transfer=(400, {"status": False, "message": "Duplicate Transfer Reference"}),
        verify="sent_success",
    )
    assert transfers.send_transfer(split["transfer_id"]) == "successful"
    assert ledger_count(conn, f"transfer:{split['transfer_id']}:paid") == 1


def test_unverified_user_transfer_waits(conn, split, monkeypatch):
    fake = use_paystack(monkeypatch)
    conn.execute("UPDATE users SET kyc_status = 'not_started' WHERE id = %s", (split["user_id"],))
    assert transfers.send_transfer(split["transfer_id"]) == "queued"
    assert fake.calls == []


def test_simulated_mode_waits_for_webhook(conn, split, monkeypatch):
    fake = use_paystack(monkeypatch)
    monkeypatch.setattr(transfers, "PAYSTACK_TRANSFERS_SIMULATED", True)
    assert transfers.send_transfer(split["transfer_id"]) == "processing"
    assert fake.calls == []


def test_signed_transfer_webhook(conn, split, monkeypatch):
    use_paystack(monkeypatch, transfer="sent_pending")
    transfers.send_transfer(split["transfer_id"])

    body = json.dumps({"event": "transfer.success", "data": {"reference": split["reference"]}}).encode()
    signature = hmac.new(PAYSTACK_SECRET_KEY.encode(), body, hashlib.sha512).hexdigest()
    response = TestClient(app).post(
        "/webhooks/paystack", content=body, headers={"x-paystack-signature": signature}
    )
    assert response.json() == {"status": "successful"}
    assert state(conn, split)[0] == "successful"

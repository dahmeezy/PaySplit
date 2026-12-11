from app.core.config import UNVERIFIED_SPLIT_LIMIT
from app.engine.split import ALLOCATED, Rule, overall_status, split
from app.ledger.service import PAYOUTS_IN_TRANSIT_ACCOUNT_ID, get_balance, post_transaction
from app.modules.transfers.service import queue_transfer


class SplitRunError(Exception):
    """The split cannot run. The message is safe to show to the user."""


def kyc_restrictions(conn, user_id, beneficiary_rule_ids):
    """Tiered limits. Until KYC is approved: no beneficiary payouts, and at most
    UNVERIFIED_SPLIT_LIMIT kobo per split into wallets. Returns (blocked_rule_ids, limit)."""
    kyc_status = conn.execute("SELECT kyc_status FROM users WHERE id = %s", (user_id,)).fetchone()[0]
    if kyc_status == "approved":
        return frozenset(), None
    return frozenset(beneficiary_rule_ids), UNVERIFIED_SPLIT_LIMIT


def user_has_rules(conn, user_id) -> bool:
    row = conn.execute("SELECT 1 FROM split_rules WHERE user_id = %s LIMIT 1", (user_id,)).fetchone()
    return row is not None


def oldest_unsplit_pay_in(conn, user_id):
    row = conn.execute(
        "SELECT p.id FROM pay_ins p LEFT JOIN split_runs r ON r.pay_in_id = p.id "
        "WHERE p.user_id = %s AND r.id IS NULL ORDER BY p.created_at LIMIT 1",
        (user_id,),
    ).fetchone()
    return str(row[0]) if row else None


def run_split(conn, user_id, pay_in_id, trigger) -> str:
    """Splits one pay-in using the user's rules. Returns the new run id.
    Everything happens in the caller's transaction: if anything fails, nothing is saved."""
    with conn.cursor() as cur:
        # Lock the salary account so two runs for this user cannot overlap.
        cur.execute(
            "SELECT ledger_account_id FROM salary_accounts WHERE user_id = %s FOR UPDATE",
            (user_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise SplitRunError("No salary account")
        salary_ledger_id = row[0]

        cur.execute(
            "SELECT p.amount, r.id FROM pay_ins p LEFT JOIN split_runs r ON r.pay_in_id = p.id "
            "WHERE p.id = %s AND p.user_id = %s",
            (pay_in_id, user_id),
        )
        row = cur.fetchone()
        if row is None:
            raise SplitRunError("Salary payment not found")
        if row[1] is not None:
            raise SplitRunError("This salary payment has already been split")
        # Split the pay-in, but never more than is actually in the salary account.
        income = min(row[0], get_balance(conn, salary_ledger_id))

        cur.execute(
            "SELECT r.id, r.label, r.kind, r.value, r.priority, r.created_at, "
            "r.wallet_id, r.beneficiary_id, w.ledger_account_id "
            "FROM split_rules r LEFT JOIN wallets w ON w.id = r.wallet_id "
            "WHERE r.user_id = %s",
            (user_id,),
        )
        rules = {str(r[0]): r for r in cur.fetchall()}
        if not rules:
            raise SplitRunError("You have no split rules")

        blocked, limit = kyc_restrictions(
            conn, user_id, [rid for rid, r in rules.items() if r[7] is not None]
        )
        result = split(
            income, [Rule(rid, r[2], r[3], r[4], r[5]) for rid, r in rules.items()], blocked, limit
        )

        cur.execute(
            "INSERT INTO split_runs (user_id, pay_in_id, trigger, income, total_allocated, remaining, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (user_id, pay_in_id, trigger, result.income, result.total_allocated, result.remaining, "pending"),
        )
        run_id = str(cur.fetchone()[0])

        line_statuses = []
        for line in result.lines:
            rule = rules[line.rule_id]
            label, kind, value, priority, wallet_id, beneficiary_id, wallet_ledger_id = (
                rule[1], rule[2], rule[3], rule[4], rule[6], rule[7], rule[8]
            )
            transaction_id = None
            if line.status == ALLOCATED:
                if wallet_id is not None:
                    destination, status = wallet_ledger_id, "successful"
                else:
                    # Waits in transit until the Paystack transfer finishes.
                    destination, status = PAYOUTS_IN_TRANSIT_ACCOUNT_ID, "pending"
                transaction_id, _ = post_transaction(
                    conn,
                    f"split:{run_id}:{line.rule_id}",
                    f"Split: {label}",
                    [(salary_ledger_id, -line.allocated), (destination, line.allocated)],
                )
            else:
                status = "skipped"
            line_statuses.append(status)
            cur.execute(
                "INSERT INTO split_run_lines (run_id, rule_id, label, kind, value, priority, "
                "wallet_id, beneficiary_id, requested, available, allocated, status, reason, "
                "ledger_transaction_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "RETURNING id",
                (run_id, line.rule_id, label, kind, value, priority, wallet_id, beneficiary_id,
                 line.requested, line.available, line.allocated, status, line.reason, transaction_id),
            )
            line_id = cur.fetchone()[0]
            if status == "pending":
                queue_transfer(conn, user_id, line_id, beneficiary_id, line.allocated)

        cur.execute(
            "UPDATE split_runs SET status = %s WHERE id = %s",
            (overall_status(line_statuses), run_id),
        )
    return run_id

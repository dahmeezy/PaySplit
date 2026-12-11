EXTERNAL_ACCOUNT_ID = "00000000-0000-0000-0000-000000000001"
# Money for beneficiaries waits here until the transfer finishes (migration 006).
PAYOUTS_IN_TRANSIT_ACCOUNT_ID = "00000000-0000-0000-0000-000000000002"


class LedgerError(Exception):
    """Base class for ledger problems."""


class UnbalancedTransaction(LedgerError):
    """Entries do not add up to zero."""


class InsufficientFunds(LedgerError):
    """An account would go below zero."""


def create_account(conn, name, kind, owner_id=None, allow_negative=False) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ledger_accounts (owner_id, name, kind, allow_negative) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (owner_id, name, kind, allow_negative),
        )
        return str(cur.fetchone()[0])


def get_balance(conn, account_id) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM ledger_entries WHERE account_id = %s",
            (account_id,),
        )
        return int(cur.fetchone()[0])


def post_transaction(conn, reference, description, entries):
    """entries is a list of (account_id, amount_in_kobo).
    Positive = money into the account, negative = money out.
    Returns (transaction_id, created). created is False if the reference
    was already posted, in which case nothing changes."""
    if len(entries) < 2:
        raise LedgerError("A transaction needs at least two entries")
    if any(amount == 0 for _, amount in entries):
        raise LedgerError("Entries cannot be zero")
    if sum(amount for _, amount in entries) != 0:
        raise UnbalancedTransaction("Entries must add up to zero")

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ledger_transactions (reference, description) "
            "VALUES (%s, %s) ON CONFLICT (reference) DO NOTHING RETURNING id",
            (reference, description),
        )
        row = cur.fetchone()
        if row is None:
            cur.execute(
                "SELECT id FROM ledger_transactions WHERE reference = %s",
                (reference,),
            )
            return str(cur.fetchone()[0]), False
        transaction_id = row[0]

        account_ids = sorted({str(account_id) for account_id, _ in entries})
        cur.execute(
            "SELECT id, allow_negative FROM ledger_accounts "
            "WHERE id = ANY(%s::uuid[]) ORDER BY id FOR UPDATE",
            (account_ids,),
        )
        accounts = {str(r[0]): r[1] for r in cur.fetchall()}
        if len(accounts) != len(account_ids):
            raise LedgerError("Unknown account in transaction")

        for account_id, amount in entries:
            cur.execute(
                "INSERT INTO ledger_entries (transaction_id, account_id, amount) "
                "VALUES (%s, %s, %s)",
                (transaction_id, account_id, amount),
            )

        for account_id in account_ids:
            if accounts[account_id]:
                continue
            cur.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM ledger_entries WHERE account_id = %s",
                (account_id,),
            )
            if cur.fetchone()[0] < 0:
                raise InsufficientFunds("Account balance cannot go below zero")

    return str(transaction_id), True
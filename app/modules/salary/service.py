import hashlib
import hmac
import secrets

from app.core.config import PAYSTACK_SECRET_KEY
from app.ledger.service import EXTERNAL_ACCOUNT_ID, create_account, post_transaction

# Paystack's dedicated virtual accounts are not enabled on our test business,
# so the salary account is kept in our own ledger (see README, Known gaps).
PROVIDER = "internal"
BANK_NAME = "PaySplit (sandbox)"


def verify_paystack_signature(body: bytes, signature: str, secret: str = PAYSTACK_SECRET_KEY) -> bool:
    """Paystack signs the raw request body with HMAC-SHA512 using the secret key."""
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)


def _new_account_number(cur) -> str:
    while True:
        number = "9" + "".join(str(secrets.randbelow(10)) for _ in range(9))
        cur.execute("SELECT 1 FROM salary_accounts WHERE account_number = %s", (number,))
        if cur.fetchone() is None:
            return number


def get_or_create_salary_account(conn, user_id: str):
    """Returns (id, account_number, account_name, bank_name, ledger_account_id)."""
    with conn.cursor() as cur:
        # Lock the user row so two requests at once cannot create two accounts.
        cur.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user_id,))
        cur.execute(
            "SELECT id, account_number, account_name, bank_name, ledger_account_id "
            "FROM salary_accounts WHERE user_id = %s",
            (user_id,),
        )
        row = cur.fetchone()
        if row is not None:
            return row

        ledger_account_id = create_account(conn, "Salary account", "salary", owner_id=user_id)
        cur.execute(
            "INSERT INTO salary_accounts "
            "(user_id, ledger_account_id, provider, account_number, account_name, bank_name) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "RETURNING id, account_number, account_name, bank_name, ledger_account_id",
            (user_id, ledger_account_id, PROVIDER, _new_account_number(cur),
             "PaySplit Salary", BANK_NAME),
        )
        return cur.fetchone()


def record_pay_in(conn, account_number: str, reference: str, amount: int, currency: str):
    """Records a salary pay-in once. Returns (result, pay_in_id, user_id) where result is
    "recorded", "duplicate" or "unknown_account"."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, user_id, ledger_account_id FROM salary_accounts WHERE account_number = %s",
            (account_number,),
        )
        row = cur.fetchone()
        if row is None:
            return "unknown_account", None, None
        salary_account_id, user_id, ledger_account_id = row

        # The ledger reference is unique, so the same provider event posts only once.
        transaction_id, created = post_transaction(
            conn,
            f"payin:paystack:{reference}",
            "Salary received",
            [(EXTERNAL_ACCOUNT_ID, -amount), (ledger_account_id, amount)],
        )
        if not created:
            return "duplicate", None, None

        cur.execute(
            "INSERT INTO pay_ins (user_id, salary_account_id, provider, provider_reference, "
            "amount, currency, ledger_transaction_id) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (user_id, salary_account_id, "paystack", reference, amount, currency, transaction_id),
        )
        pay_in_id = cur.fetchone()[0]
    return "recorded", str(pay_in_id), str(user_id)

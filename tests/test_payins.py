import hashlib
import hmac
import uuid

import psycopg
import pytest

from app.core.config import DATABASE_URL
from app.ledger.service import get_balance
from app.modules.salary.service import (
    get_or_create_salary_account,
    record_pay_in,
    verify_paystack_signature,
)

SECRET = "sk_test_example"


def sign(body: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()


# --- Signature checks (no database) ---

def test_valid_signature_is_accepted():
    body = b'{"event":"charge.success"}'
    assert verify_paystack_signature(body, sign(body), SECRET)


def test_tampered_body_is_rejected():
    body = b'{"amount":100}'
    assert not verify_paystack_signature(b'{"amount":999}', sign(body), SECRET)


def test_wrong_secret_is_rejected():
    body = b"{}"
    assert not verify_paystack_signature(body, sign(body, "someone-else"), SECRET)


def test_missing_signature_or_secret_is_rejected():
    assert not verify_paystack_signature(b"{}", "", SECRET)
    assert not verify_paystack_signature(b"{}", sign(b"{}"), "")


# --- Pay-ins (real database, everything rolled back) ---

@pytest.fixture
def conn():
    connection = psycopg.connect(DATABASE_URL)
    yield connection
    connection.rollback()
    connection.close()


@pytest.fixture
def account(conn):
    user_id = conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0]
    row = get_or_create_salary_account(conn, str(user_id))
    return {"user_id": str(user_id), "number": row[1], "ledger": row[4]}


def test_salary_account_is_created_once(conn, account):
    again = get_or_create_salary_account(conn, account["user_id"])
    assert again[1] == account["number"]
    assert len(account["number"]) == 10


def test_pay_in_credits_the_salary_account(conn, account):
    result, pay_in_id, user_id = record_pay_in(conn, account["number"], f"ref-{uuid.uuid4()}", 50_000_000, "NGN")
    assert result == "recorded"
    assert pay_in_id is not None
    assert user_id == account["user_id"]
    assert get_balance(conn, account["ledger"]) == 50_000_000


def test_same_pay_in_twice_is_recorded_once(conn, account):
    reference = f"ref-{uuid.uuid4()}"
    assert record_pay_in(conn, account["number"], reference, 1_000, "NGN")[0] == "recorded"
    assert record_pay_in(conn, account["number"], reference, 1_000, "NGN")[0] == "duplicate"
    assert get_balance(conn, account["ledger"]) == 1_000
    count = conn.execute(
        "SELECT COUNT(*) FROM pay_ins WHERE provider_reference = %s", (reference,)
    ).fetchone()[0]
    assert count == 1


def test_unknown_account_number_records_nothing(conn):
    assert record_pay_in(conn, "0000000000", f"ref-{uuid.uuid4()}", 1_000, "NGN")[0] == "unknown_account"

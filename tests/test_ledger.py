import uuid

import psycopg
import pytest

from app.core.config import DATABASE_URL
from app.ledger.service import (
    EXTERNAL_ACCOUNT_ID,
    InsufficientFunds,
    UnbalancedTransaction,
    create_account,
    get_balance,
    post_transaction,
)


@pytest.fixture
def conn():
    connection = psycopg.connect(DATABASE_URL)
    yield connection
    connection.rollback()
    connection.close()


def ref():
    return f"test:{uuid.uuid4()}"


def fund(conn, account_id, amount):
    post_transaction(
        conn, ref(), "test funding",
        [(EXTERNAL_ACCOUNT_ID, -amount), (account_id, amount)],
    )


def test_pay_in_updates_balance(conn):
    wallet = create_account(conn, "test wallet", "wallet")
    fund(conn, wallet, 1_000)
    assert get_balance(conn, wallet) == 1_000


def test_unbalanced_transaction_is_rejected(conn):
    wallet = create_account(conn, "test wallet", "wallet")
    with pytest.raises(UnbalancedTransaction):
        post_transaction(conn, ref(), "bad", [(EXTERNAL_ACCOUNT_ID, -500), (wallet, 400)])


def test_same_reference_posts_only_once(conn):
    wallet = create_account(conn, "test wallet", "wallet")
    reference = ref()
    entries = [(EXTERNAL_ACCOUNT_ID, -700), (wallet, 700)]
    _, created_first = post_transaction(conn, reference, "salary", entries)
    _, created_second = post_transaction(conn, reference, "salary", entries)
    assert created_first is True
    assert created_second is False
    assert get_balance(conn, wallet) == 700


def test_overdraft_is_rejected_and_balance_unchanged(conn):
    wallet = create_account(conn, "test wallet", "wallet")
    other = create_account(conn, "test other", "wallet")
    fund(conn, wallet, 1_000)
    with pytest.raises(InsufficientFunds):
        with conn.transaction():
            post_transaction(conn, ref(), "too much", [(wallet, -1_500), (other, 1_500)])
    assert get_balance(conn, wallet) == 1_000
    assert get_balance(conn, other) == 0


def test_ledger_rows_cannot_be_changed_or_deleted(conn):
    wallet = create_account(conn, "test wallet", "wallet")
    fund(conn, wallet, 1_000)
    with pytest.raises(psycopg.errors.RaiseException):
        with conn.transaction():
            conn.execute("UPDATE ledger_entries SET amount = 1 WHERE account_id = %s", (wallet,))
    with pytest.raises(psycopg.errors.RaiseException):
        with conn.transaction():
            conn.execute("DELETE FROM ledger_entries WHERE account_id = %s", (wallet,))


def test_all_entries_in_the_ledger_sum_to_zero(conn):
    wallet = create_account(conn, "test wallet", "wallet")
    fund(conn, wallet, 2_500)
    total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM ledger_entries").fetchone()[0]
    assert total == 0
import uuid

import psycopg
import pytest

from app.core.config import DATABASE_URL
from app.ledger.service import PAYOUTS_IN_TRANSIT_ACCOUNT_ID, create_account, get_balance
from app.modules.salary.service import get_or_create_salary_account, record_pay_in
from app.modules.splits.service import SplitRunError, oldest_unsplit_pay_in, run_split


@pytest.fixture
def conn():
    connection = psycopg.connect(DATABASE_URL)
    yield connection
    connection.rollback()
    connection.close()


@pytest.fixture
def unverified_user(conn):
    user_id = str(conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])
    account = get_or_create_salary_account(conn, user_id)
    return {"id": user_id, "number": account[1], "salary_ledger": account[4]}


@pytest.fixture
def user(conn, unverified_user):
    conn.execute("UPDATE users SET kyc_status = 'approved' WHERE id = %s", (unverified_user["id"],))
    return unverified_user


def add_wallet(conn, user):
    ledger_id = create_account(conn, "test wallet", "wallet", owner_id=user["id"])
    wallet_id = conn.execute(
        "INSERT INTO wallets (user_id, name, ledger_account_id) VALUES (%s, 'w', %s) RETURNING id",
        (user["id"], ledger_id),
    ).fetchone()[0]
    return wallet_id, ledger_id


def add_beneficiary(conn, user):
    return conn.execute(
        "INSERT INTO beneficiaries (user_id, name, bank_code, account_number) "
        "VALUES (%s, 'b', '058', '0123456789') RETURNING id",
        (user["id"],),
    ).fetchone()[0]


def add_rule(conn, user, kind, value, priority, wallet_id=None, beneficiary_id=None):
    conn.execute(
        "INSERT INTO split_rules (user_id, label, kind, value, priority, wallet_id, beneficiary_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (user["id"], f"rule-{priority}", kind, value, priority, wallet_id, beneficiary_id),
    )


def pay(conn, user, amount):
    _, pay_in_id, _ = record_pay_in(conn, user["number"], f"ref-{uuid.uuid4()}", amount, "NGN")
    return pay_in_id


def lines(conn, run_id):
    return conn.execute(
        "SELECT status, reason, allocated FROM split_run_lines WHERE run_id = %s ORDER BY priority",
        (run_id,),
    ).fetchall()


def run_row(conn, run_id):
    return conn.execute(
        "SELECT status, income, total_allocated, remaining, trigger FROM split_runs WHERE id = %s",
        (run_id,),
    ).fetchone()


def test_split_moves_money_in_the_ledger(conn, user):
    wallet_id, wallet_ledger = add_wallet(conn, user)
    beneficiary_id = add_beneficiary(conn, user)
    add_rule(conn, user, "fixed", 600, 1, wallet_id=wallet_id)
    add_rule(conn, user, "fixed", 300, 2, beneficiary_id=beneficiary_id)
    transit_before = get_balance(conn, PAYOUTS_IN_TRANSIT_ACCOUNT_ID)

    run_id = run_split(conn, user["id"], pay(conn, user, 1_000), "automatic")

    assert get_balance(conn, wallet_ledger) == 600
    assert get_balance(conn, PAYOUTS_IN_TRANSIT_ACCOUNT_ID) - transit_before == 300
    assert get_balance(conn, user["salary_ledger"]) == 100  # remainder stays in salary account
    assert [(s, a) for s, _, a in lines(conn, run_id)] == [("successful", 600), ("pending", 300)]
    assert run_row(conn, run_id) == ("pending", 1_000, 900, 100, "automatic")


def test_unaffordable_rule_is_skipped_and_status_partial(conn, user):
    w1, _ = add_wallet(conn, user)
    w2, _ = add_wallet(conn, user)
    add_rule(conn, user, "fixed", 800, 1, wallet_id=w1)
    add_rule(conn, user, "fixed", 500, 2, wallet_id=w2)

    run_id = run_split(conn, user["id"], pay(conn, user, 1_000), "manual")

    assert lines(conn, run_id) == [("successful", None, 800), ("skipped", "insufficient_funds", 0)]
    assert run_row(conn, run_id)[0] == "partially_completed"
    assert get_balance(conn, user["salary_ledger"]) == 200


def test_same_pay_in_cannot_be_split_twice(conn, user):
    wallet_id, wallet_ledger = add_wallet(conn, user)
    add_rule(conn, user, "fixed", 100, 1, wallet_id=wallet_id)
    pay_in_id = pay(conn, user, 1_000)
    run_split(conn, user["id"], pay_in_id, "automatic")
    with pytest.raises(SplitRunError):
        run_split(conn, user["id"], pay_in_id, "manual")
    assert get_balance(conn, wallet_ledger) == 100


def test_no_rules_refuses_to_run(conn, user):
    with pytest.raises(SplitRunError):
        run_split(conn, user["id"], pay(conn, user, 1_000), "manual")


def test_oldest_unsplit_pay_in_is_found(conn, user):
    wallet_id, _ = add_wallet(conn, user)
    add_rule(conn, user, "fixed", 100, 1, wallet_id=wallet_id)
    first = pay(conn, user, 1_000)
    second = pay(conn, user, 1_000)
    assert oldest_unsplit_pay_in(conn, user["id"]) == first
    run_split(conn, user["id"], first, "automatic")
    assert oldest_unsplit_pay_in(conn, user["id"]) == second


def test_other_users_pay_in_cannot_be_split(conn, user):
    other = str(conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])
    get_or_create_salary_account(conn, other)
    with pytest.raises(SplitRunError):
        run_split(conn, other, pay(conn, user, 1_000), "manual")


def test_ledger_still_sums_to_zero(conn, user):
    wallet_id, _ = add_wallet(conn, user)
    add_rule(conn, user, "percent", 3_333, 1, wallet_id=wallet_id)
    run_split(conn, user["id"], pay(conn, user, 100_001), "automatic")
    assert conn.execute("SELECT SUM(amount) FROM ledger_entries").fetchone()[0] == 0


def test_unverified_user_cannot_pay_beneficiaries(conn, unverified_user):
    user = unverified_user
    wallet_id, wallet_ledger = add_wallet(conn, user)
    add_rule(conn, user, "fixed", 300, 1, beneficiary_id=add_beneficiary(conn, user))
    add_rule(conn, user, "fixed", 200, 2, wallet_id=wallet_id)

    run_id = run_split(conn, user["id"], pay(conn, user, 1_000), "automatic")

    assert lines(conn, run_id) == [("skipped", "kyc_required", 0), ("successful", None, 200)]
    assert get_balance(conn, wallet_ledger) == 200
    assert get_balance(conn, user["salary_ledger"]) == 800


def test_unverified_user_is_capped_per_split(conn, unverified_user):
    user = unverified_user
    wallet_id, wallet_ledger = add_wallet(conn, user)
    add_rule(conn, user, "fixed", 6_000_000, 1, wallet_id=wallet_id)  # 60,000 naira > 50,000 cap

    run_id = run_split(conn, user["id"], pay(conn, user, 100_000_000), "automatic")

    assert lines(conn, run_id) == [("skipped", "limit_exceeded", 0)]
    assert get_balance(conn, wallet_ledger) == 0

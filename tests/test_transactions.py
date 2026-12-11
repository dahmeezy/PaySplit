import contextlib
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

import app.modules.transactions.router as transactions_router
from app.core.config import DATABASE_URL
from app.ledger.service import create_account
from app.main import app
from app.modules.auth.deps import get_current_user
from app.modules.salary.service import get_or_create_salary_account, record_pay_in
from app.modules.splits.service import run_split


@pytest.fixture
def conn():
    connection = psycopg.connect(DATABASE_URL)
    yield connection
    connection.rollback()
    connection.close()


@pytest.fixture
def client(conn, monkeypatch):
    """Endpoints use the test connection, so everything is rolled back afterwards."""
    user_id = str(conn.execute(
        "INSERT INTO users (email, password_hash, kyc_status) VALUES (%s, 'x', 'approved') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])
    number = get_or_create_salary_account(conn, user_id)[1]
    ledger_id = create_account(conn, "Savings", "wallet", owner_id=user_id)
    wallet_id = conn.execute(
        "INSERT INTO wallets (user_id, name, ledger_account_id) VALUES (%s, 'Savings', %s) RETURNING id",
        (user_id, ledger_id),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO split_rules (user_id, label, kind, value, priority, wallet_id) "
        "VALUES (%s, 'Save', 'fixed', 300, 1, %s)",
        (user_id, wallet_id),
    )
    _, pay_in_id, _ = record_pay_in(conn, number, f"ref-{uuid.uuid4()}", 1_000, "NGN")
    run_split(conn, user_id, pay_in_id, "automatic")

    monkeypatch.setattr(transactions_router, "get_connection", lambda: contextlib.nullcontext(conn))
    app.dependency_overrides[get_current_user] = lambda: {"id": user_id, "email": "t@example.com"}
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_balances_match_the_ledger(client):
    body = client.get("/balances").json()
    assert body["salary_account"] == 700
    assert body["wallets"] == [{"name": "Savings", "balance": 300}]
    assert body["wallets_total"] == 300


def test_history_is_paginated_and_newest_first(client):
    body = client.get("/transactions?page_size=2").json()
    assert body["total"] == 3  # pay-in into salary, salary out, wallet in
    assert len(body["items"]) == 2
    assert body["items"][0]["type"] == "split_allocation"
    assert client.get("/transactions?page=2&page_size=2").json()["items"][0]["type"] == "salary_received"


def test_history_can_filter_by_type(client):
    items = client.get("/transactions?type=salary_received").json()["items"]
    assert [(i["type"], i["amount"]) for i in items] == [("salary_received", 1_000)]


def test_receipt_shows_source_and_destination(client):
    reference = client.get("/transactions?type=split_allocation").json()["items"][0]["reference"]
    receipt = client.get(f"/transactions/{reference}/receipt").json()
    assert (receipt["from"], receipt["to"], receipt["amount"]) == ("Salary account", "Wallet: Savings", 300)


def test_receipt_of_someone_else_is_not_found(client):
    assert client.get("/transactions/payin:paystack:not-mine/receipt").status_code == 404


def test_statement_csv_net_change_equals_balances(client):
    response = client.get("/statements.csv?start=2000-01-01&end=2100-01-01")
    assert response.headers["content-type"].startswith("text/csv")
    last_line = response.text.strip().splitlines()[-1]
    assert last_line.endswith(",1000,")  # 700 salary + 300 wallet

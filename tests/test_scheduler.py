import contextlib
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

import app.modules.splits.router as splits_router
import app.modules.splits.scheduler as scheduler
from app.core.config import DATABASE_URL
from app.ledger.service import create_account
from app.main import app
from app.modules.salary.service import get_or_create_salary_account, record_pay_in


def test_scheduler_rejects_wrong_token(monkeypatch):
    monkeypatch.setattr(splits_router, "SCHEDULER_TOKEN", "right-token")
    client = TestClient(app)
    assert client.post("/splits/scheduler/run", headers={"X-Scheduler-Token": "wrong"}).status_code == 401
    assert client.post("/splits/scheduler/run").status_code == 401


def test_scheduler_is_off_without_a_token(monkeypatch):
    monkeypatch.setattr(splits_router, "SCHEDULER_TOKEN", "")
    assert TestClient(app).post("/splits/scheduler/run").status_code == 503


@pytest.fixture
def conn(monkeypatch):
    connection = psycopg.connect(DATABASE_URL)
    monkeypatch.setattr(scheduler, "get_connection", lambda: contextlib.nullcontext(connection))
    yield connection
    connection.rollback()
    connection.close()


def test_waiting_pay_in_is_split_once(conn):
    user_id = str(conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])
    number = get_or_create_salary_account(conn, user_id)[1]
    # Salary arrives before the user has any rules, so it waits.
    _, pay_in_id, _ = record_pay_in(conn, number, f"ref-{uuid.uuid4()}", 1_000, "NGN")
    ledger_id = create_account(conn, "w", "wallet", owner_id=user_id)
    wallet_id = conn.execute(
        "INSERT INTO wallets (user_id, name, ledger_account_id) VALUES (%s, 'w', %s) RETURNING id",
        (user_id, ledger_id),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO split_rules (user_id, label, kind, value, priority, wallet_id) "
        "VALUES (%s, 'Save', 'fixed', 100, 1, %s)",
        (user_id, wallet_id),
    )

    scheduler.split_waiting_pay_ins()
    scheduler.split_waiting_pay_ins()  # running again must not split it twice

    runs = conn.execute(
        "SELECT trigger FROM split_runs WHERE pay_in_id = %s", (pay_in_id,)
    ).fetchall()
    assert runs == [("automatic",)]

import contextlib
import smtplib
import uuid

import psycopg
import pytest

import app.modules.notifications.service as notifications
import app.notifications.email as email
from app.core.config import DATABASE_URL
from app.ledger.service import create_account
from app.modules.salary.service import get_or_create_salary_account, record_pay_in
from app.modules.splits.service import run_split


def test_naira_formatting():
    assert notifications.naira(12_345_678) == "NGN 123,456.78"
    assert notifications.naira(5) == "NGN 0.05"


def test_email_is_skipped_when_not_configured(monkeypatch):
    monkeypatch.setattr(email, "MAILTRAP_SMTP_USER", "")
    assert email.send_email("a@example.com", "s", "b") is False


def test_email_failure_never_raises(monkeypatch):
    monkeypatch.setattr(email, "MAILTRAP_SMTP_USER", "user")
    monkeypatch.setattr(email, "MAILTRAP_SMTP_PASSWORD", "pass")

    def broken_smtp(*args, **kwargs):
        raise smtplib.SMTPConnectError(421, "down")

    monkeypatch.setattr(email.smtplib, "SMTP", broken_smtp)
    assert email.send_email("a@example.com", "s", "b") is False


@pytest.fixture
def conn(monkeypatch):
    connection = psycopg.connect(DATABASE_URL)
    monkeypatch.setattr(notifications, "get_connection", lambda: contextlib.nullcontext(connection))
    yield connection
    connection.rollback()
    connection.close()


@pytest.fixture
def user_id(conn):
    return str(conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])


def test_split_completed_is_saved_and_emailed(conn, user_id, sent_emails):
    number = get_or_create_salary_account(conn, user_id)[1]
    _, pay_in_id, _ = record_pay_in(conn, number, f"ref-{uuid.uuid4()}", 100_000, "NGN")
    ledger_id = create_account(conn, "w", "wallet", owner_id=user_id)
    wallet_id = conn.execute(
        "INSERT INTO wallets (user_id, name, ledger_account_id) VALUES (%s, 'w', %s) RETURNING id",
        (user_id, ledger_id),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO split_rules (user_id, label, kind, value, priority, wallet_id) "
        "VALUES (%s, 'Savings', 'fixed', 30000, 1, %s)",
        (user_id, wallet_id),
    )
    run_id = run_split(conn, user_id, pay_in_id, "manual")

    notifications.notify_split_completed(user_id, run_id)

    assert len(sent_emails) == 1
    assert sent_emails[0]["subject"] == "Your salary split: successful"
    assert "Savings: NGN 300.00 successful" in sent_emails[0]["body"]
    row = conn.execute(
        "SELECT kind, email_sent FROM notifications WHERE user_id = %s", (user_id,)
    ).fetchone()
    assert row == ("split_completed", True)


def test_verification_result_notification(conn, user_id, sent_emails):
    notifications.notify_verification_result(user_id, "rejected", "identity_not_found")
    assert sent_emails[0]["subject"] == "We could not verify your identity"
    assert "identity_not_found" in sent_emails[0]["body"]


def test_notification_failure_is_swallowed(monkeypatch, sent_emails):
    def broken():
        raise psycopg.OperationalError("database down")

    monkeypatch.setattr(notifications, "get_connection", broken)
    notifications.notify(str(uuid.uuid4()), "split_completed", "s", "b")  # must not raise
    assert sent_emails == []


def test_email_waits_and_retries_when_rate_limited(monkeypatch):
    monkeypatch.setattr(email, "MAILTRAP_SMTP_USER", "user")
    monkeypatch.setattr(email, "MAILTRAP_SMTP_PASSWORD", "pass")
    monkeypatch.setattr(email.time, "sleep", lambda seconds: None)
    attempts = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            attempts.append(1)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, *args):
            pass

        def send_message(self, message):
            if len(attempts) < 2:
                raise smtplib.SMTPDataError(550, b"5.7.0 Too many emails per second.")

    monkeypatch.setattr(email.smtplib, "SMTP", FakeSMTP)
    assert email.send_email("a@example.com", "s", "b") is True
    assert len(attempts) == 2

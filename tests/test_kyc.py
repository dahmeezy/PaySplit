import uuid

import psycopg
import pytest

from app.core.config import DATABASE_URL
from app.kyc.dojah import interpret
from app.modules.kyc.service import get_kyc_status, record_kyc_result

# --- Reading Dojah's answers (no network, no database) ---

def test_selfie_match_is_approved():
    body = {"entity": {"selfie_verification": {"match": True, "confidence_value": 99.9}}}
    assert interpret(200, body) == ("approved", None)


def test_selfie_mismatch_is_rejected():
    body = {"entity": {"selfie_verification": {"match": False, "confidence_value": 12.0}}}
    assert interpret(200, body) == ("rejected", "selfie_mismatch")


def test_missing_selfie_result_is_rejected():
    assert interpret(200, {"entity": {}}) == ("rejected", "selfie_mismatch")


def test_unknown_id_number_is_rejected():
    assert interpret(404, None) == ("rejected", "identity_not_found")


def test_provider_failure_is_an_error_not_a_rejection():
    assert interpret(500, None) == ("error", "provider_unavailable")
    assert interpret(401, None) == ("error", "provider_unavailable")


# --- Recording results (real database, rolled back) ---

@pytest.fixture
def conn():
    connection = psycopg.connect(DATABASE_URL)
    yield connection
    connection.rollback()
    connection.close()


@pytest.fixture
def user_id(conn):
    return str(conn.execute(
        "INSERT INTO users (email, password_hash) VALUES (%s, 'x') RETURNING id",
        (f"test-{uuid.uuid4()}@example.com",),
    ).fetchone()[0])


def test_new_user_is_not_started(conn, user_id):
    assert get_kyc_status(conn, user_id) == "not_started"


def test_approval_updates_status_and_stores_only_last4(conn, user_id):
    record_kyc_result(conn, user_id, "nin", "70123456789", "approved", None)
    assert get_kyc_status(conn, user_id) == "approved"
    row = conn.execute("SELECT * FROM kyc_checks WHERE user_id = %s", (user_id,)).fetchone()
    assert "6789" in row
    assert "70123456789" not in [str(v) for v in row]


def test_rejection_updates_status(conn, user_id):
    record_kyc_result(conn, user_id, "bvn", "12345678901", "rejected", "identity_not_found")
    assert get_kyc_status(conn, user_id) == "rejected"


def test_provider_error_is_recorded_but_status_unchanged(conn, user_id):
    record_kyc_result(conn, user_id, "bvn", "12345678901", "error", "provider_unavailable")
    assert get_kyc_status(conn, user_id) == "not_started"
    count = conn.execute("SELECT COUNT(*) FROM kyc_checks WHERE user_id = %s", (user_id,)).fetchone()[0]
    assert count == 1

import uuid

from fastapi.testclient import TestClient

import app.modules.auth.router as auth_router
from app.main import app


def test_reset_email_contains_the_token():
    body = auth_router.reset_email_body("abc123")
    assert "abc123" in body
    assert "POST /auth/reset-password" in body


def test_unknown_email_gets_same_answer_and_no_email(monkeypatch):
    sent = []
    monkeypatch.setattr(auth_router, "send_email", lambda *args: sent.append(args) or True)
    response = TestClient(app).post(
        "/auth/forgot-password", json={"email": f"nobody-{uuid.uuid4()}@example.com"}
    )
    assert response.status_code == 200
    assert response.json() == {"message": "If that email is registered, a reset link has been sent."}
    assert sent == []

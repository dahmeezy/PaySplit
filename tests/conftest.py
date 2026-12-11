import pytest

import app.modules.notifications.service as notifications


@pytest.fixture(autouse=True)
def sent_emails(monkeypatch):
    """Tests never send real email. Emails are collected in this list instead."""
    sent = []

    def fake_send(to, subject, body):
        sent.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(notifications, "send_email", fake_send)
    return sent

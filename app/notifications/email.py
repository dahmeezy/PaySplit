"""Email sender for the Mailtrap email sandbox. The only code that sends email.

Two ways to reach the same sandbox inbox:
- HTTPS API (used when MAILTRAP_API_TOKEN and MAILTRAP_INBOX_ID are set).
  Needed on Railway, which blocks outgoing SMTP on its free and Hobby plans.
- SMTP (used otherwise, e.g. on a laptop).
"""
import json
import logging
import smtplib
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import parseaddr

from app.core.config import (
    EMAIL_FROM,
    MAILTRAP_API_TOKEN,
    MAILTRAP_API_URL,
    MAILTRAP_INBOX_ID,
    MAILTRAP_SMTP_HOST,
    MAILTRAP_SMTP_PASSWORD,
    MAILTRAP_SMTP_PORT,
    MAILTRAP_SMTP_USER,
)

logger = logging.getLogger(__name__)

# Mailtrap's free sandbox accepts only a few emails per second and refuses the
# rest ("Too many emails per second"). We wait and try again.
RETRY_WAIT_SECONDS = (3, 6)


def _send_with_api(to: str, subject: str, body: str) -> str | None:
    """Returns None if sent, "retry" if rate limited, or an error name."""
    sender_name, sender_email = parseaddr(EMAIL_FROM)
    request = urllib.request.Request(
        f"{MAILTRAP_API_URL.rstrip('/')}/api/send/{MAILTRAP_INBOX_ID}",
        data=json.dumps({
            "from": {"email": sender_email, "name": sender_name},
            "to": [{"email": to}],
            "subject": subject,
            "text": body,
        }).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {MAILTRAP_API_TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "paysplit-backend",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15):
            return None
    except urllib.error.HTTPError as e:
        return "retry" if e.code == 429 else f"HTTP {e.code}"
    except (urllib.error.URLError, TimeoutError) as e:
        return type(e).__name__


def _send_with_smtp(to: str, subject: str, body: str) -> str | None:
    """Returns None if sent, "retry" if rate limited, or an error name."""
    message = EmailMessage()
    message["From"] = EMAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(MAILTRAP_SMTP_HOST, MAILTRAP_SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            smtp.login(MAILTRAP_SMTP_USER, MAILTRAP_SMTP_PASSWORD)
            smtp.send_message(message)
        return None
    except smtplib.SMTPResponseException as e:
        return "retry" if "Too many emails" in str(e.smtp_error) else type(e).__name__
    except (smtplib.SMTPException, OSError) as e:
        return type(e).__name__


def send_email(to: str, subject: str, body: str) -> bool:
    """Returns True if Mailtrap accepted the email. Never raises."""
    if MAILTRAP_API_TOKEN and MAILTRAP_INBOX_ID:
        send = _send_with_api
    elif MAILTRAP_SMTP_USER and MAILTRAP_SMTP_PASSWORD:
        send = _send_with_smtp
    else:
        logger.info("Email is not configured, skipped: %s", subject)
        return False
    for wait in (*RETRY_WAIT_SECONDS, None):
        error = send(to, subject, body)
        if error is None:
            return True
        if error == "retry" and wait is not None:
            time.sleep(wait)
            continue
        break
    # Never log the recipient address, the token or the credentials.
    logger.warning("Email could not be sent (%s): %s", error, subject)
    return False

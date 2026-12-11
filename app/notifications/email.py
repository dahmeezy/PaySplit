"""SMTP email sender (Mailtrap sandbox by default). The only code that sends email."""
import logging
import smtplib
import time
from email.message import EmailMessage

from app.core.config import (
    EMAIL_FROM,
    MAILTRAP_SMTP_HOST,
    MAILTRAP_SMTP_PASSWORD,
    MAILTRAP_SMTP_PORT,
    MAILTRAP_SMTP_USER,
)

logger = logging.getLogger(__name__)

# Mailtrap's free sandbox accepts only a few emails per second and answers
# "550 Too many emails per second" to the rest. We wait and try again.
RETRY_WAIT_SECONDS = (3, 6)


def send_email(to: str, subject: str, body: str) -> bool:
    """Returns True if the email was handed to the SMTP server. Never raises."""
    if not MAILTRAP_SMTP_USER or not MAILTRAP_SMTP_PASSWORD:
        logger.info("Email is not configured, skipped: %s", subject)
        return False
    message = EmailMessage()
    message["From"] = EMAIL_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    for wait in (*RETRY_WAIT_SECONDS, None):
        try:
            with smtplib.SMTP(MAILTRAP_SMTP_HOST, MAILTRAP_SMTP_PORT, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(MAILTRAP_SMTP_USER, MAILTRAP_SMTP_PASSWORD)
                smtp.send_message(message)
            return True
        except smtplib.SMTPResponseException as e:
            if wait is not None and "Too many emails" in str(e.smtp_error):
                time.sleep(wait)
                continue
            error = type(e).__name__
        except (smtplib.SMTPException, OSError) as e:
            error = type(e).__name__
        # Never log the recipient address or the credentials.
        logger.warning("Email could not be sent (%s): %s", error, subject)
        return False
    return False

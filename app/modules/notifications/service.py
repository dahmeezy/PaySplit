"""Notifications for key events. Each one is saved (GET /notifications) and emailed.

These functions never raise: a failed notification must never undo or block a
payment. Call them after the money transaction has committed.
"""
import logging

from app.core.database import get_connection
from app.notifications.email import send_email

logger = logging.getLogger(__name__)


def naira(kobo: int) -> str:
    return f"NGN {kobo // 100:,}.{kobo % 100:02d}"


def notify(user_id, kind, subject, body) -> None:
    try:
        with get_connection() as conn:
            email = conn.execute("SELECT email FROM users WHERE id = %s", (user_id,)).fetchone()[0]
            notification_id = conn.execute(
                "INSERT INTO notifications (user_id, kind, subject, body) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (user_id, kind, subject, body),
            ).fetchone()[0]
        if send_email(email, subject, body):
            with get_connection() as conn:
                conn.execute("UPDATE notifications SET email_sent = true WHERE id = %s", (notification_id,))
    except Exception:
        logger.exception("Notification failed: %s", kind)


def notify_split_completed(user_id, run_id) -> None:
    try:
        with get_connection() as conn:
            income, allocated, remaining, status = conn.execute(
                "SELECT income, total_allocated, remaining, status FROM split_runs "
                "WHERE id = %s AND user_id = %s",
                (run_id, user_id),
            ).fetchone()
            lines = conn.execute(
                "SELECT label, allocated, status, reason FROM split_run_lines "
                "WHERE run_id = %s ORDER BY priority, created_at",
                (run_id,),
            ).fetchall()
    except Exception:
        logger.exception("Could not load split %s for notification", run_id)
        return
    body = [
        f"Your salary of {naira(income)} has been split.",
        f"Status: {status}",
        "",
    ]
    for label, amount, line_status, reason in lines:
        detail = f" ({reason})" if reason else ""
        body.append(f"- {label}: {naira(amount)} {line_status}{detail}")
    body += ["", f"Total split: {naira(allocated)}", f"Left in your salary account: {naira(remaining)}"]
    notify(user_id, "split_completed", f"Your salary split: {status}", "\n".join(body))


def notify_verification_result(user_id, result, reason) -> None:
    if result == "approved":
        subject = "Your identity is verified"
        body = "Your identity has been verified. Payouts to your beneficiaries are now unlocked."
    else:
        subject = "We could not verify your identity"
        body = (
            f"Your verification was not successful (reason: {reason}).\n"
            "Please check your BVN/NIN and selfie and try again."
        )
    notify(user_id, "verification_result", subject, body)


def notify_transfer_failed(user_id, beneficiary_name, amount, reason) -> None:
    notify(
        user_id,
        "transfer_failed",
        "A transfer from your split failed",
        f"Your transfer of {naira(amount)} to {beneficiary_name} failed (reason: {reason}).\n"
        "The money has been returned to your salary account.",
    )

from fastapi import APIRouter, Depends

from app.core.database import get_connection
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", summary="My notifications, newest first")
def list_notifications(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, kind, subject, body, email_sent, created_at FROM notifications "
            "WHERE user_id = %s ORDER BY created_at DESC LIMIT 50",
            (user["id"],),
        ).fetchall()
    return [
        {"id": str(r[0]), "kind": r[1], "subject": r[2], "body": r[3],
         "email_sent": r[4], "created_at": r[5].isoformat()}
        for r in rows
    ]

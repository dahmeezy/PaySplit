from fastapi import APIRouter, Depends

from app.core.database import get_connection
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.get("", summary="My payouts to beneficiaries, newest first")
def list_transfers(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT t.id, t.reference, b.name, t.amount, t.status, t.failure_reason, "
            "l.run_id, t.created_at, t.updated_at FROM transfers t "
            "JOIN beneficiaries b ON b.id = t.beneficiary_id "
            "JOIN split_run_lines l ON l.id = t.split_line_id "
            "WHERE t.user_id = %s ORDER BY t.created_at DESC LIMIT 50",
            (user["id"],),
        ).fetchall()
    return [
        {
            "id": str(r[0]),
            "reference": r[1],
            "beneficiary": r[2],
            "amount": r[3],
            "status": r[4],  # queued, processing, successful or failed
            "failure_reason": r[5],
            "split_id": str(r[6]),
            "created_at": r[7].isoformat(),
            "updated_at": r[8].isoformat(),
        }
        for r in rows
    ]

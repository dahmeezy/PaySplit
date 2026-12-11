import hmac
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel

from app.core.config import SCHEDULER_TOKEN
from app.core.database import get_connection
from app.modules.auth.deps import get_current_user
from app.modules.notifications.service import notify_split_completed
from app.modules.splits.scheduler import split_waiting_pay_ins
from app.modules.splits.service import SplitRunError, oldest_unsplit_pay_in, run_split
from app.modules.transfers.service import check_stuck_transfers, send_queued_transfers

router = APIRouter(prefix="/splits", tags=["splits"])

RUN_SELECT = (
    "SELECT id, pay_in_id, trigger, income, total_allocated, remaining, status, created_at "
    "FROM split_runs "
)


class RunNowIn(BaseModel):
    pay_in_id: UUID | None = None  # leave empty to split the oldest salary not yet split


def _run_out(r):
    return {
        "id": str(r[0]),
        "pay_in_id": str(r[1]),
        "trigger": r[2],
        "income": r[3],
        "total_allocated": r[4],
        "remaining": r[5],
        "status": r[6],
        "created_at": r[7].isoformat(),
    }


def _line_out(r):
    return {
        "rule_id": str(r[0]),
        "label": r[1],
        "kind": r[2],
        "value": r[3],
        "priority": r[4],
        "wallet_id": str(r[5]) if r[5] else None,
        "beneficiary_id": str(r[6]) if r[6] else None,
        "requested": r[7],
        "available": r[8],
        "allocated": r[9],
        "status": r[10],
        "reason": r[11],
    }


def _get_run(conn, run_id, user_id):
    run = conn.execute(RUN_SELECT + "WHERE id = %s AND user_id = %s", (run_id, user_id)).fetchone()
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Split not found")
    lines = conn.execute(
        "SELECT rule_id, label, kind, value, priority, wallet_id, beneficiary_id, "
        "requested, available, allocated, status, reason FROM split_run_lines "
        "WHERE run_id = %s ORDER BY priority, created_at",
        (run_id,),
    ).fetchall()
    return {**_run_out(run), "lines": [_line_out(line) for line in lines]}


@router.post("/run-now", status_code=status.HTTP_201_CREATED, summary="Split a salary payment now")
def run_now(body: RunNowIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        pay_in_id = str(body.pay_in_id) if body.pay_in_id else oldest_unsplit_pay_in(conn, user["id"])
        if pay_in_id is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No salary is waiting to be split")
        try:
            run_id = run_split(conn, user["id"], pay_in_id, "manual")
        except SplitRunError as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    # The split is committed now. Send the payouts, then notify.
    send_queued_transfers(run_id)
    notify_split_completed(user["id"], run_id)
    with get_connection() as conn:
        return _get_run(conn, run_id, user["id"])


@router.get("", summary="My split runs, newest first")
def list_runs(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        rows = conn.execute(
            RUN_SELECT + "WHERE user_id = %s ORDER BY created_at DESC LIMIT 50",
            (user["id"],),
        ).fetchall()
    return [_run_out(r) for r in rows]


@router.get("/{run_id}", summary="One split run with each rule's result")
def get_run(run_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        return _get_run(conn, run_id, user["id"])


@router.post("/scheduler/run", summary="Run the scheduled jobs (called by cron)")
def scheduler_run(x_scheduler_token: str = Header(default="")):
    if not SCHEDULER_TOKEN:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Scheduler is not configured")
    if not hmac.compare_digest(x_scheduler_token.encode(), SCHEDULER_TOKEN.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid scheduler token")
    splits = split_waiting_pay_ins()
    # Retry transfers still queued (e.g. waiting for KYC) and check stuck ones.
    return {"splits": splits, "transfers_sent": send_queued_transfers(), "transfers_checked": check_stuck_transfers()}

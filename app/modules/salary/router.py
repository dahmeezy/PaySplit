import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from starlette.concurrency import run_in_threadpool

from app.core.database import get_connection
from app.ledger.service import get_balance
from app.modules.auth.deps import get_current_user
from app.modules.notifications.service import notify_split_completed
from app.modules.splits.service import run_split, user_has_rules
from app.modules.transfers.service import handle_transfer_event, send_queued_transfers
from app.modules.salary.service import (
    get_or_create_salary_account,
    record_pay_in,
    verify_paystack_signature,
)

router = APIRouter(tags=["salary"])
TRANSFER_EVENTS = ("transfer.success", "transfer.failed", "transfer.reversed")
logger = logging.getLogger(__name__)


def _out(conn, row):
    return {
        "id": str(row[0]),
        "account_number": row[1],
        "account_name": row[2],
        "bank_name": row[3],
        "balance": get_balance(conn, row[4]),
    }


@router.post("/salary-account", summary="Create my salary account (returns the existing one if it exists)")
def create_salary_account(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        row = get_or_create_salary_account(conn, user["id"])
        return _out(conn, row)


@router.get("/salary-account", summary="My salary account details and balance")
def get_salary_account(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, account_number, account_name, bank_name, ledger_account_id "
                "FROM salary_accounts WHERE user_id = %s",
                (user["id"],),
            )
            row = cur.fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No salary account yet")
        return _out(conn, row)


def _record(account_number, reference, amount, currency):
    # 1. Save the pay-in. This commits on its own, so salary is never lost.
    with get_connection() as conn:
        result, pay_in_id, user_id = record_pay_in(conn, account_number, reference, amount, currency)
    if result != "recorded":
        return {"status": result}

    # 2. Split it automatically if the user has rules. If this fails, the salary
    #    stays in the salary account and the user can use Run now.
    try:
        with get_connection() as conn:
            if not user_has_rules(conn, user_id):
                return {"status": result, "split": "waiting_for_rules"}
            run_id = run_split(conn, user_id, pay_in_id, "automatic")
    except Exception:
        logger.exception("Automatic split failed for pay-in %s", reference)
        return {"status": result, "split": "failed_to_start"}
    send_queued_transfers(run_id)
    notify_split_completed(user_id, run_id)
    return {"status": result, "split_id": run_id}


@router.post("/webhooks/paystack", summary="Paystack events (signature checked)")
async def paystack_webhook(request: Request):
    body = await request.body()
    if not verify_paystack_signature(body, request.headers.get("x-paystack-signature", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        event = json.loads(body)
        if event.get("event") in TRANSFER_EVENTS:
            transfer_reference = str(event["data"]["reference"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed event")
    if event.get("event") in TRANSFER_EVENTS:
        result = await run_in_threadpool(handle_transfer_event, event["event"], transfer_reference)
        logger.info("Paystack %s %s: %s", event["event"], transfer_reference, result)
        return {"status": result}

    try:
        if event.get("event") != "charge.success":
            return {"status": "ignored"}
        data = event["data"]
        reference = str(data["reference"])
        amount = data["amount"]
        currency = data["currency"]
        account_number = str(data["authorization"]["receiver_bank_account_number"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed event")

    if type(amount) is not int or amount <= 0 or currency != "NGN" or not reference:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported amount or currency")

    outcome = await run_in_threadpool(_record, account_number, reference, amount, currency)
    logger.info("Paystack pay-in %s: %s", reference, outcome)
    # Always 200 for a valid, signed event, so Paystack does not keep retrying.
    return outcome

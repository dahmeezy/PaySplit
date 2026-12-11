import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from starlette.concurrency import run_in_threadpool

from app.core.database import get_connection
from app.ledger.service import get_balance
from app.modules.auth.deps import get_current_user
from app.modules.salary.service import (
    get_or_create_salary_account,
    record_pay_in,
    verify_paystack_signature,
)

router = APIRouter(tags=["salary"])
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
    with get_connection() as conn:
        return record_pay_in(conn, account_number, reference, amount, currency)


@router.post("/webhooks/paystack", summary="Paystack events (signature checked)")
async def paystack_webhook(request: Request):
    body = await request.body()
    if not verify_paystack_signature(body, request.headers.get("x-paystack-signature", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        event = json.loads(body)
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

    result = await run_in_threadpool(_record, account_number, reference, amount, currency)
    logger.info("Paystack pay-in %s: %s", reference, result)
    # Always 200 for a valid, signed event, so Paystack does not keep retrying.
    return {"status": result}

import csv
import io
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.core.database import get_connection
from app.modules.auth.deps import get_current_user

router = APIRouter(tags=["transactions"])

# One row per ledger entry on one of the user's own accounts (salary or wallet).
# The status comes from the split line when the entry is a payout still in progress.
ENTRIES_SQL = (
    "SELECT t.reference, t.description, a.kind, a.name, e.amount, "
    "COALESCE(l.status, 'successful'), e.created_at "
    "FROM ledger_entries e "
    "JOIN ledger_accounts a ON a.id = e.account_id "
    "JOIN ledger_transactions t ON t.id = e.transaction_id "
    "LEFT JOIN split_run_lines l ON l.ledger_transaction_id = t.id "
    "WHERE a.owner_id = %s "
)


def _type(reference):
    if reference.startswith("payin:"):
        return "salary_received"
    if reference.startswith("split:"):
        return "split_allocation"
    if reference.startswith("transfer:"):
        return "transfer_refund"  # only refunds touch the user's own accounts
    return "other"


def _entry_out(r):
    return {
        "reference": r[0],
        "description": r[1],
        "type": _type(r[0]),
        "account": "salary" if r[2] == "salary" else f"wallet: {r[3]}",
        "amount": r[4],  # kobo; positive = money in, negative = money out
        "status": r[5],
        "created_at": r[6].isoformat(),
    }


@router.get("/balances", summary="Salary account, wallets and payouts in progress")
def balances(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT a.kind, a.name, COALESCE(SUM(e.amount), 0) FROM ledger_accounts a "
            "LEFT JOIN ledger_entries e ON e.account_id = a.id "
            "WHERE a.owner_id = %s GROUP BY a.id, a.kind, a.name ORDER BY a.created_at",
            (user["id"],),
        ).fetchall()
        pending = conn.execute(
            "SELECT COALESCE(SUM(l.allocated), 0) FROM split_run_lines l "
            "JOIN split_runs r ON r.id = l.run_id WHERE r.user_id = %s AND l.status = 'pending'",
            (user["id"],),
        ).fetchone()[0]
    salary = sum(r[2] for r in rows if r[0] == "salary")
    wallets = [{"name": r[1], "balance": r[2]} for r in rows if r[0] == "wallet"]
    return {
        "salary_account": salary,
        "wallets": wallets,
        "wallets_total": sum(w["balance"] for w in wallets),
        "payouts_pending": pending,
    }


@router.get("/transactions", summary="My transaction history, newest first")
def transactions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    type: str | None = Query(None, pattern="^(salary_received|split_allocation|transfer_refund)$"),
    user: dict = Depends(get_current_user),
):
    prefix = {"salary_received": "payin:%", "split_allocation": "split:%",
              "transfer_refund": "transfer:%", None: "%"}[type]
    with get_connection() as conn:
        total = conn.execute(
            "SELECT COUNT(*) FROM ledger_entries e JOIN ledger_accounts a ON a.id = e.account_id "
            "JOIN ledger_transactions t ON t.id = e.transaction_id "
            "WHERE a.owner_id = %s AND t.reference LIKE %s",
            (user["id"], prefix),
        ).fetchone()[0]
        rows = conn.execute(
            ENTRIES_SQL + "AND t.reference LIKE %s ORDER BY e.created_at DESC, e.id DESC LIMIT %s OFFSET %s",
            (user["id"], prefix, page_size, (page - 1) * page_size),
        ).fetchall()
    return {"page": page, "page_size": page_size, "total": total, "items": [_entry_out(r) for r in rows]}


@router.get("/transactions/{reference}/receipt", summary="Receipt for one transaction")
def receipt(reference: str, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT a.kind, a.name, a.owner_id, e.amount, t.description, t.created_at, "
            "COALESCE(l.status, 'successful'), b.name "
            "FROM ledger_transactions t "
            "JOIN ledger_entries e ON e.transaction_id = t.id "
            "JOIN ledger_accounts a ON a.id = e.account_id "
            "LEFT JOIN split_run_lines l ON l.ledger_transaction_id = t.id "
            "LEFT JOIN beneficiaries b ON b.id = l.beneficiary_id "
            "WHERE t.reference = %s",
            (reference,),
        ).fetchall()
    # Only the owner of one of the accounts involved can see the receipt.
    if not rows or not any(str(r[2]) == user["id"] for r in rows):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    def label(r):
        if r[0] == "external":
            return "Employer (salary pay-in)"
        if r[0] == "clearing":
            return f"Beneficiary: {r[7]}" if r[7] else "Beneficiary"
        return "Salary account" if r[0] == "salary" else f"Wallet: {r[1]}"

    source = next(r for r in rows if r[3] < 0)
    destination = next(r for r in rows if r[3] > 0)
    return {
        "reference": reference,
        "description": source[4],
        "date": source[5].isoformat(),
        "amount": destination[3],
        "currency": "NGN",
        "from": label(source),
        "to": label(destination),
        "status": source[6],
    }


@router.get("/statements.csv", summary="Download my statement as CSV")
def statement(
    start: date = Query(..., description="YYYY-MM-DD"),
    end: date = Query(..., description="YYYY-MM-DD, inclusive"),
    user: dict = Depends(get_current_user),
):
    if end < start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="end is before start")
    start_at = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(end + timedelta(days=1), time.min, tzinfo=timezone.utc)
    with get_connection() as conn:
        rows = conn.execute(
            ENTRIES_SQL + "AND e.created_at >= %s AND e.created_at < %s ORDER BY e.created_at, e.id",
            (user["id"], start_at, end_at),
        ).fetchall()

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["date", "reference", "type", "description", "account", "amount_kobo", "status"])
    for r in rows:
        item = _entry_out(r)
        writer.writerow([item["created_at"], item["reference"], item["type"], item["description"],
                         item["account"], item["amount"], item["status"]])
    writer.writerow(["", "", "", "Net change", "", sum(r[4] for r in rows), ""])
    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="statement_{start}_{end}.csv"'},
    )

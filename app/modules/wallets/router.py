from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.core.database import get_connection
from app.ledger.service import create_account, get_balance
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/wallets", tags=["wallets"])


class WalletIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)


def _not_found():
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wallet not found")


@router.post("", status_code=status.HTTP_201_CREATED)
def create_wallet(body: WalletIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        account_id = create_account(conn, body.name, "wallet", owner_id=user["id"])
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO wallets (user_id, name, ledger_account_id) "
                "VALUES (%s, %s, %s) RETURNING id",
                (user["id"], body.name, account_id),
            )
            wallet_id = cur.fetchone()[0]
    return {"id": str(wallet_id), "name": body.name, "balance": 0}


@router.get("")
def list_wallets(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, ledger_account_id FROM wallets "
                "WHERE user_id = %s AND deleted_at IS NULL ORDER BY created_at",
                (user["id"],),
            )
            rows = cur.fetchall()
        return [
            {"id": str(r[0]), "name": r[1], "balance": get_balance(conn, r[2])}
            for r in rows
        ]


@router.get("/{wallet_id}")
def get_wallet(wallet_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, ledger_account_id FROM wallets "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
                (wallet_id, user["id"]),
            )
            row = cur.fetchone()
        if row is None:
            raise _not_found()
        return {"id": str(wallet_id), "name": row[0], "balance": get_balance(conn, row[1])}


@router.put("/{wallet_id}")
def update_wallet(wallet_id: UUID, body: WalletIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE wallets SET name = %s "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL "
                "RETURNING ledger_account_id",
                (body.name, wallet_id, user["id"]),
            )
            row = cur.fetchone()
        if row is None:
            raise _not_found()
        return {"id": str(wallet_id), "name": body.name, "balance": get_balance(conn, row[0])}


@router.delete("/{wallet_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_wallet(wallet_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT ledger_account_id FROM wallets "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
                (wallet_id, user["id"]),
            )
            row = cur.fetchone()
            if row is None:
                raise _not_found()
            if get_balance(conn, row[0]) != 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Wallet still has a balance",
                )
            cur.execute("SELECT 1 FROM split_rules WHERE wallet_id = %s LIMIT 1", (wallet_id,))
            if cur.fetchone() is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Wallet is used by a split rule",
                )
            cur.execute(
                "UPDATE wallets SET deleted_at = now() WHERE id = %s AND user_id = %s",
                (wallet_id, user["id"]),
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
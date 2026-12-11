from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.core.database import get_connection
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/beneficiaries", tags=["beneficiaries"])


class BeneficiaryIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    bank_code: str = Field(min_length=3, max_length=10)
    account_number: str = Field(pattern=r"^\d{10}$")


def _not_found():
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Beneficiary not found")


def _out(row):
    return {
        "id": str(row[0]),
        "name": row[1],
        "bank_code": row[2],
        "account_number": "******" + row[3][-4:],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_beneficiary(body: BeneficiaryIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO beneficiaries (user_id, name, bank_code, account_number) "
                "VALUES (%s, %s, %s, %s) RETURNING id, name, bank_code, account_number",
                (user["id"], body.name, body.bank_code, body.account_number),
            )
            row = cur.fetchone()
    return _out(row)


@router.get("")
def list_beneficiaries(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, bank_code, account_number FROM beneficiaries "
                "WHERE user_id = %s AND deleted_at IS NULL ORDER BY created_at",
                (user["id"],),
            )
            rows = cur.fetchall()
    return [_out(r) for r in rows]


@router.get("/{beneficiary_id}")
def get_beneficiary(beneficiary_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, bank_code, account_number FROM beneficiaries "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
                (beneficiary_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise _not_found()
    return _out(row)


@router.put("/{beneficiary_id}")
def update_beneficiary(
    beneficiary_id: UUID, body: BeneficiaryIn, user: dict = Depends(get_current_user)
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE beneficiaries SET name = %s, bank_code = %s, account_number = %s "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL "
                "RETURNING id, name, bank_code, account_number",
                (body.name, body.bank_code, body.account_number, beneficiary_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise _not_found()
    return _out(row)


@router.delete("/{beneficiary_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_beneficiary(beneficiary_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM beneficiaries "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
                (beneficiary_id, user["id"]),
            )
            if cur.fetchone() is None:
                raise _not_found()
            cur.execute(
                "SELECT 1 FROM split_rules WHERE beneficiary_id = %s LIMIT 1",
                (beneficiary_id,),
            )
            if cur.fetchone() is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Beneficiary is used by a split rule",
                )
            cur.execute(
                "UPDATE beneficiaries SET deleted_at = now() WHERE id = %s AND user_id = %s",
                (beneficiary_id, user["id"]),
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
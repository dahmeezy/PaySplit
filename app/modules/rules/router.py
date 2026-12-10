from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, model_validator

from app.core.database import get_connection
from app.engine.split import Rule, SplitError, split
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/rules", tags=["rules"])


class RuleIn(BaseModel):
    label: str = Field(min_length=1, max_length=50)
    kind: Literal["fixed", "percent", "remainder"]
    value: int = Field(default=0, ge=0)
    wallet_id: UUID | None = None
    beneficiary_id: UUID | None = None

    @model_validator(mode="after")
    def check_shape(self):
        if (self.wallet_id is None) == (self.beneficiary_id is None):
            raise ValueError("Provide exactly one of wallet_id or beneficiary_id")
        if self.kind == "fixed" and self.value <= 0:
            raise ValueError("Fixed rules need a value above 0 (in kobo)")
        if self.kind == "percent" and not 1 <= self.value <= 10_000:
            raise ValueError("Percent rules need a value from 1 to 10000 (basis points)")
        if self.kind == "remainder" and self.value != 0:
            raise ValueError("Remainder rules must have value 0")
        return self


def _not_found():
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")


def _out(r):
    return {
        "id": str(r[0]),
        "label": r[1],
        "kind": r[2],
        "value": r[3],
        "wallet_id": str(r[4]) if r[4] else None,
        "beneficiary_id": str(r[5]) if r[5] else None,
    }


def _check_destination(cur, user_id, body):
    if body.wallet_id is not None:
        cur.execute(
            "SELECT 1 FROM wallets WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
            (body.wallet_id, user_id),
        )
    else:
        cur.execute(
            "SELECT 1 FROM beneficiaries WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
            (body.beneficiary_id, user_id),
        )
    if cur.fetchone() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Destination not found")


def _check_rule_set(cur, user_id, body, rule_id=None):
    if body.kind == "remainder":
        cur.execute(
            "SELECT 1 FROM split_rules WHERE user_id = %s AND kind = 'remainder' "
            "AND id IS DISTINCT FROM %s::uuid LIMIT 1",
            (user_id, rule_id),
        )
        if cur.fetchone() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You already have a remainder rule",
            )
    if body.kind == "percent":
        cur.execute(
            "SELECT COALESCE(SUM(value), 0) FROM split_rules "
            "WHERE user_id = %s AND kind = 'percent' AND id IS DISTINCT FROM %s::uuid",
            (user_id, rule_id),
        )
        if cur.fetchone()[0] + body.value > 10_000:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Percentage rules would add up to more than 100%",
            )


@router.get("/preview")
def preview(income: int = Query(ge=0), user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, kind, value FROM split_rules WHERE user_id = %s ORDER BY created_at",
                (user["id"],),
            )
            rows = cur.fetchall()
    rules = [Rule(str(r[0]), r[1], r[2]) for r in rows]
    try:
        result = split(income, rules)
    except SplitError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e))
    return {
        "income": income,
        "allocations": [{"rule_id": a.destination_id, "amount": a.amount} for a in result.allocations],
        "unallocated": result.unallocated,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            _check_destination(cur, user["id"], body)
            _check_rule_set(cur, user["id"], body)
            cur.execute(
                "INSERT INTO split_rules (user_id, label, kind, value, wallet_id, beneficiary_id) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                "RETURNING id, label, kind, value, wallet_id, beneficiary_id",
                (user["id"], body.label, body.kind, body.value, body.wallet_id, body.beneficiary_id),
            )
            row = cur.fetchone()
    return _out(row)


@router.get("")
def list_rules(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, label, kind, value, wallet_id, beneficiary_id FROM split_rules "
                "WHERE user_id = %s ORDER BY created_at",
                (user["id"],),
            )
            rows = cur.fetchall()
    return [_out(r) for r in rows]


@router.get("/{rule_id}")
def get_rule(rule_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, label, kind, value, wallet_id, beneficiary_id FROM split_rules "
                "WHERE id = %s AND user_id = %s",
                (rule_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise _not_found()
    return _out(row)


@router.put("/{rule_id}")
def update_rule(rule_id: UUID, body: RuleIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            _check_destination(cur, user["id"], body)
            _check_rule_set(cur, user["id"], body, rule_id)
            cur.execute(
                "UPDATE split_rules SET label = %s, kind = %s, value = %s, "
                "wallet_id = %s, beneficiary_id = %s "
                "WHERE id = %s AND user_id = %s "
                "RETURNING id, label, kind, value, wallet_id, beneficiary_id",
                (body.label, body.kind, body.value, body.wallet_id,
                 body.beneficiary_id, rule_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise _not_found()
    return _out(row)


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM split_rules WHERE id = %s AND user_id = %s RETURNING id",
                (rule_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
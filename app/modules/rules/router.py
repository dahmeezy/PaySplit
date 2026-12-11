from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, model_validator

from app.core.database import get_connection
from app.engine.split import Rule, SplitError, split
from app.modules.auth.deps import get_current_user
from app.modules.splits.service import kyc_restrictions

router = APIRouter(prefix="/rules", tags=["rules"])


class RuleIn(BaseModel):
    label: str = Field(min_length=1, max_length=50)
    kind: Literal["fixed", "percent"]
    value: int = Field(ge=1, description="Kobo for fixed rules, basis points (1-10000) for percent rules")
    priority: int = Field(ge=1, le=10, description="1 runs first, 10 runs last")
    wallet_id: UUID | None = None
    beneficiary_id: UUID | None = None

    @model_validator(mode="after")
    def check_shape(self):
        if (self.wallet_id is None) == (self.beneficiary_id is None):
            raise ValueError("Provide exactly one of wallet_id or beneficiary_id")
        if self.kind == "percent" and self.value > 10_000:
            raise ValueError("Percent rules need a value from 1 to 10000 (basis points)")
        return self


def _not_found():
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")


def _destination_taken():
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="This destination already has a rule. Edit that rule instead.",
    )


def _out(r):
    return {
        "id": str(r[0]),
        "label": r[1],
        "kind": r[2],
        "value": r[3],
        "wallet_id": str(r[4]) if r[4] else None,
        "beneficiary_id": str(r[5]) if r[5] else None,
        "priority": r[6],
    }


def _check_destination(cur, user_id, body, rule_id=None):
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

    # One rule per wallet or beneficiary.
    if body.wallet_id is not None:
        cur.execute(
            "SELECT 1 FROM split_rules WHERE user_id = %s AND wallet_id = %s "
            "AND id IS DISTINCT FROM %s::uuid",
            (user_id, body.wallet_id, rule_id),
        )
    else:
        cur.execute(
            "SELECT 1 FROM split_rules WHERE user_id = %s AND beneficiary_id = %s "
            "AND id IS DISTINCT FROM %s::uuid",
            (user_id, body.beneficiary_id, rule_id),
        )
    if cur.fetchone() is not None:
        raise _destination_taken()


def _check_percent_total(cur, user_id, body, rule_id=None):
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
def preview(income: int = Query(ge=0, description="Salary in kobo"), user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, kind, value, priority, created_at, beneficiary_id FROM split_rules "
                "WHERE user_id = %s",
                (user["id"],),
            )
            rows = cur.fetchall()
        # Same KYC limits as a real split, so the preview never over-promises.
        blocked, limit = kyc_restrictions(conn, user["id"], [str(r[0]) for r in rows if r[5]])
    rules = [Rule(str(r[0]), r[1], r[2], r[3], r[4]) for r in rows]
    try:
        result = split(income, rules, blocked, limit)
    except SplitError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e))
    return {
        "income": result.income,
        "status": result.status,
        "total_allocated": result.total_allocated,
        "remaining": result.remaining,
        "lines": [
            {
                "rule_id": line.rule_id,
                "priority": line.priority,
                "requested": line.requested,
                "available": line.available,
                "allocated": line.allocated,
                "status": line.status,
                "reason": line.reason,
            }
            for line in result.lines
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleIn, user: dict = Depends(get_current_user)):
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                _check_destination(cur, user["id"], body)
                _check_percent_total(cur, user["id"], body)
                cur.execute(
                    "INSERT INTO split_rules "
                    "(user_id, label, kind, value, wallet_id, beneficiary_id, priority) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id, label, kind, value, wallet_id, beneficiary_id, priority",
                    (user["id"], body.label, body.kind, body.value,
                     body.wallet_id, body.beneficiary_id, body.priority),
                )
                row = cur.fetchone()
    except psycopg.errors.UniqueViolation:
        raise _destination_taken()
    return _out(row)


@router.get("")
def list_rules(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, label, kind, value, wallet_id, beneficiary_id, priority FROM split_rules "
                "WHERE user_id = %s ORDER BY priority, created_at",
                (user["id"],),
            )
            rows = cur.fetchall()
    return [_out(r) for r in rows]


@router.get("/{rule_id}")
def get_rule(rule_id: UUID, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, label, kind, value, wallet_id, beneficiary_id, priority FROM split_rules WHERE id = %s AND user_id = %s",
                (rule_id, user["id"]),
            )
            row = cur.fetchone()
    if row is None:
        raise _not_found()
    return _out(row)


@router.put("/{rule_id}")
def update_rule(rule_id: UUID, body: RuleIn, user: dict = Depends(get_current_user)):
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                _check_destination(cur, user["id"], body, rule_id)
                _check_percent_total(cur, user["id"], body, rule_id)
                cur.execute(
                    "UPDATE split_rules SET label = %s, kind = %s, value = %s, "
                    "wallet_id = %s, beneficiary_id = %s, priority = %s "
                    "WHERE id = %s AND user_id = %s RETURNING id, label, kind, value, wallet_id, beneficiary_id, priority",
                    (body.label, body.kind, body.value, body.wallet_id,
                     body.beneficiary_id, body.priority, rule_id, user["id"]),
                )
                row = cur.fetchone()
    except psycopg.errors.UniqueViolation:
        raise _destination_taken()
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

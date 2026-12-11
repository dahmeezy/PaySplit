from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import UNVERIFIED_SPLIT_LIMIT
from app.core.database import get_connection
from app.kyc import dojah
from app.modules.auth.deps import get_current_user
from app.modules.kyc.service import get_kyc_status, record_kyc_result
from app.modules.notifications.service import notify_verification_result

router = APIRouter(prefix="/kyc", tags=["kyc"])

NEXT_STEP = {
    "not_started": "Verify your identity with POST /kyc/verify to unlock payouts to beneficiaries.",
    "rejected": "Verification failed. Check your BVN/NIN and selfie, then try POST /kyc/verify again.",
    "approved": None,
}


class VerifyIn(BaseModel):
    id_type: Literal["bvn", "nin"]
    id_number: str = Field(pattern=r"^\d{11}$", description="11-digit BVN or NIN. Never stored.")
    selfie_image: str = Field(min_length=100, description="Selfie as a base64-encoded JPEG")


def _status_out(kyc_status):
    return {
        "kyc_status": kyc_status,
        "next_step": NEXT_STEP[kyc_status],
        "limits": {
            "beneficiary_payouts": kyc_status == "approved",
            "max_per_split_kobo": None if kyc_status == "approved" else UNVERIFIED_SPLIT_LIMIT,
        },
    }


@router.get("", summary="My verification status and limits")
def get_kyc(user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        return _status_out(get_kyc_status(conn, user["id"]))


@router.post("/verify", summary="Verify my BVN or NIN with a selfie (Dojah)")
def verify(body: VerifyIn, user: dict = Depends(get_current_user)):
    with get_connection() as conn:
        if get_kyc_status(conn, user["id"]) == "approved":
            return _status_out("approved")

    # Call the provider outside any database transaction.
    result, reason = dojah.verify_identity(body.id_type, body.id_number, body.selfie_image)

    with get_connection() as conn:
        record_kyc_result(conn, user["id"], body.id_type, body.id_number, result, reason)
    if result == "error":
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Verification provider unavailable. Please try again later.",
        )
    notify_verification_result(user["id"], result, reason)
    out = _status_out(result)
    out["reason"] = reason
    return out

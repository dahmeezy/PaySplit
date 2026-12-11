"""Dojah adapter. The only code that talks to Dojah.

It answers in PaySplit's own terms: ("approved" | "rejected" | "error", reason),
so the rest of the app does not depend on Dojah's response format.
"""
import json
import logging
import urllib.error
import urllib.request

from app.core.config import DOJAH_APP_ID, DOJAH_BASE_URL, DOJAH_SECRET_KEY

PROVIDER = "dojah"
logger = logging.getLogger(__name__)

# BVN or NIN lookup plus a selfie face match, in one request.
PATHS = {"bvn": "/api/v1/kyc/bvn/verify", "nin": "/api/v1/kyc/nin/verify"}


def interpret(status_code: int, body: dict | None) -> tuple[str, str | None]:
    """Turn Dojah's answer into (result, reason)."""
    if status_code in (400, 404):
        return "rejected", "identity_not_found"
    if status_code != 200 or not isinstance(body, dict):
        return "error", "provider_unavailable"
    selfie = (body.get("entity") or {}).get("selfie_verification") or {}
    if selfie.get("match") is True:
        return "approved", None
    return "rejected", "selfie_mismatch"


def verify_identity(id_type: str, id_number: str, selfie_image: str) -> tuple[str, str | None]:
    if not DOJAH_APP_ID or not DOJAH_SECRET_KEY:
        return "error", "provider_not_configured"
    request = urllib.request.Request(
        DOJAH_BASE_URL.rstrip("/") + PATHS[id_type],
        data=json.dumps({id_type: id_number, "selfie_image": selfie_image}).encode(),
        method="POST",
        headers={
            "AppId": DOJAH_APP_ID,
            "Authorization": DOJAH_SECRET_KEY,
            "Content-Type": "application/json",
            "User-Agent": "paysplit-backend",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return interpret(response.status, json.loads(response.read()))
    except urllib.error.HTTPError as e:
        return interpret(e.code, None)
    except (urllib.error.URLError, TimeoutError, ValueError):
        # Never log the request: it contains the ID number and the selfie.
        logger.warning("Dojah request failed")
        return "error", "provider_unavailable"

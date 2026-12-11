"""Paystack transfers adapter. The only code that calls the Paystack API.

Every function returns (http_status, data). http_status is None when Paystack
could not be reached (network error or timeout): the outcome is then UNKNOWN,
and the caller must not assume the transfer failed.
"""
import json
import logging
import urllib.error
import urllib.request

from app.core.config import PAYSTACK_SECRET_KEY

BASE_URL = "https://api.paystack.co"
logger = logging.getLogger(__name__)


def _call(method: str, path: str, body: dict | None = None) -> tuple[int | None, dict]:
    request = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Authorization": f"Bearer {PAYSTACK_SECRET_KEY}",
            "Content-Type": "application/json",
            # Paystack's firewall blocks Python's default User-Agent.
            "User-Agent": "paysplit-backend",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError, ValueError):
        # Never log the request: it contains the account number.
        logger.warning("Paystack request failed: %s %s", method, path.split("/")[1])
        return None, {}


def create_recipient(name: str, account_number: str, bank_code: str):
    return _call("POST", "/transferrecipient", {
        "type": "nuban",
        "name": name,
        "account_number": account_number,
        "bank_code": bank_code,
        "currency": "NGN",
    })


def initiate_transfer(amount: int, recipient_code: str, reference: str, reason: str):
    return _call("POST", "/transfer", {
        "source": "balance",
        "amount": amount,
        "recipient": recipient_code,
        "reference": reference,
        "reason": reason,
    })


def verify_transfer(reference: str):
    return _call("GET", f"/transfer/verify/{reference}")


def outcome(transfer_status: str | None) -> str:
    """Map Paystack's transfer status to ours: successful, failed or processing."""
    if transfer_status == "success":
        return "successful"
    if transfer_status in ("failed", "reversed", "abandoned", "rejected", "blocked"):
        return "failed"
    return "processing"  # pending, otp, received, queued, ...

"""Send a signed Paystack transfer event (transfer.success or transfer.failed)
to the PaySplit webhook, for a transfer that is waiting for Paystack's answer.

Use it with PAYSTACK_TRANSFERS_SIMULATED=true: Paystack test mode cannot pay our
beneficiaries, so this script plays Paystack's part and signs the event with
PAYSTACK_SECRET_KEY, exactly as Paystack does. Get the reference from GET /transfers.

Usage:
    uv run python scripts/send_test_transfer_event.py REFERENCE success|failed [BASE_URL]

Sending the same event twice shows that a transfer is only finished once.
"""
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request

from dotenv import load_dotenv

EVENTS = {"success": "transfer.success", "failed": "transfer.failed"}


def main():
    if len(sys.argv) < 3 or sys.argv[2] not in EVENTS:
        print(__doc__)
        sys.exit(1)
    reference = sys.argv[1]
    base_url = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8000"

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
    secret = os.getenv("PAYSTACK_SECRET_KEY")
    if not secret:
        sys.exit("PAYSTACK_SECRET_KEY is not set in .env")

    event = {
        "event": EVENTS[sys.argv[2]],
        "data": {"reference": reference, "status": sys.argv[2], "currency": "NGN"},
    }
    body = json.dumps(event).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
    request = urllib.request.Request(
        base_url.rstrip("/") + "/webhooks/paystack",
        data=body,
        headers={"Content-Type": "application/json", "x-paystack-signature": signature},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            print(response.status, response.read().decode())
    except urllib.error.HTTPError as e:
        print(e.code, e.read().decode())


if __name__ == "__main__":
    main()

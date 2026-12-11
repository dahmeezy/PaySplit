"""Send a signed, Paystack-format salary pay-in to the PaySplit webhook.

Paystack test mode cannot fund a salary account for us (dedicated virtual
accounts are not enabled on the test business), so this script plays the
part of Paystack: it builds a charge.success event and signs it with
PAYSTACK_SECRET_KEY, exactly as Paystack does.

Usage:
    uv run python scripts/send_test_payin.py ACCOUNT_NUMBER AMOUNT_IN_KOBO [REFERENCE] [BASE_URL]

Sending the same REFERENCE twice shows that the pay-in is only recorded once.
"""
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

from dotenv import load_dotenv


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    account_number = sys.argv[1]
    amount = int(sys.argv[2])
    reference = sys.argv[3] if len(sys.argv) > 3 else f"test-{uuid.uuid4()}"
    base_url = sys.argv[4] if len(sys.argv) > 4 else "http://127.0.0.1:8000"

    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
    secret = os.getenv("PAYSTACK_SECRET_KEY")
    if not secret:
        sys.exit("PAYSTACK_SECRET_KEY is not set in .env")

    event = {
        "event": "charge.success",
        "data": {
            "reference": reference,
            "amount": amount,
            "currency": "NGN",
            "channel": "dedicated_nuban",
            "authorization": {"receiver_bank_account_number": account_number},
        },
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
    print("reference:", reference)


if __name__ == "__main__":
    main()

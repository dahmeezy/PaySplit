import os
from dotenv import load_dotenv

# load variable from .env file
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
SECRET_KEY=os.environ["SECRET_KEY"]
# "or" also catches a variable that is present but left empty in .env
ALGORITHM = os.getenv("ALGORITHM") or "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES") or 60)

# Local development only. Never turn on in a deployed app.
DEBUG = os.getenv("DEBUG", "").lower() == "true"

# Paystack test secret key. Also used to check webhook signatures.
PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY") or ""

# Dojah KYC (sandbox). Keys come from Dojah dashboard > Developers > Configuration.
DOJAH_APP_ID = os.getenv("DOJAH_APP_ID") or ""
DOJAH_SECRET_KEY = os.getenv("DOJAH_SECRET_KEY") or ""
DOJAH_BASE_URL = os.getenv("DOJAH_BASE_URL") or "https://sandbox.dojah.io"

# Tiered limits: until KYC is approved, a split can put at most this much
# (in kobo) into wallets, and nothing can be paid out to beneficiaries.
UNVERIFIED_SPLIT_LIMIT = int(os.getenv("UNVERIFIED_SPLIT_LIMIT") or 5_000_000)  # 50,000 naira

# Shared secret for POST /scheduler/run (sent by the GitHub Actions cron).
# Empty means the endpoint is switched off.
SCHEDULER_TOKEN = os.getenv("SCHEDULER_TOKEN") or ""

# Email through SMTP. Defaults point at Mailtrap's email sandbox, which catches
# every email in a test inbox. Empty user/password means emails are skipped.
MAILTRAP_SMTP_HOST = os.getenv("MAILTRAP_SMTP_HOST") or "sandbox.smtp.mailtrap.io"
MAILTRAP_SMTP_PORT = int(os.getenv("MAILTRAP_SMTP_PORT") or 2525)
MAILTRAP_SMTP_USER = os.getenv("MAILTRAP_SMTP_USER") or ""
MAILTRAP_SMTP_PASSWORD = os.getenv("MAILTRAP_SMTP_PASSWORD") or ""
EMAIL_FROM = os.getenv("EMAIL_FROM") or "PaySplit <no-reply@paysplit.test>"
# Mailtrap sandbox HTTPS API. When both are set, emails go through it instead of
# SMTP (Railway blocks outgoing SMTP on its free plans). Token: Mailtrap >
# Settings > API Tokens. Inbox ID: the number in your sandbox's URL.
MAILTRAP_API_TOKEN = os.getenv("MAILTRAP_API_TOKEN") or ""
MAILTRAP_INBOX_ID = os.getenv("MAILTRAP_INBOX_ID") or ""
MAILTRAP_API_URL = os.getenv("MAILTRAP_API_URL") or "https://sandbox.api.mailtrap.io"

# Paystack test mode has no money to send and our test business cannot create
# transfer recipients. When true, transfers are not sent to Paystack: they stay
# "processing" until a signed transfer.success / transfer.failed webhook arrives
# (see scripts/send_test_transfer_event.py). Default false = real Paystack calls.
PAYSTACK_TRANSFERS_SIMULATED = os.getenv("PAYSTACK_TRANSFERS_SIMULATED", "").lower() == "true"

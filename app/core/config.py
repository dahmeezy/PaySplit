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

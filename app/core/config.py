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

from pwdlib import PasswordHash
from datetime import datetime, timedelta, timezone
import jwt
from jwt.exceptions import InvalidTokenError

from app.core.config import SECRET_KEY
from app.core.config import ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES

password_hasher= PasswordHash.recommended()


def hash_password(plain_password:str) -> str:
    return password_hasher.hash(plain_password)

def verify_password(plain_password:str, hashed_password:str) -> bool:
    return password_hasher.verify(plain_password, hashed_password)

# Create a JWT token with user ID and expiry
def create_access_token(user_id: str | int, expires_delta: timedelta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)) -> str:
    expire = datetime.now(timezone.utc) + expires_delta
    payload = {
        "sub": str(user_id),  # "sub" (subject) is the standard JWT claim for user ID
        "exp": expire,        # "exp" (expiration time) is automatically validated on decode
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


# Decode and validate a JWT token
def decode_access_token(token: str) -> dict | None:
    try:
        # Automatically verifies signature and checks if "exp" has passed
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except InvalidTokenError:
        # Catches ExpiredSignatureError, InvalidSignatureError, DecodeError, etc.
        return None
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import APIRouter, BackgroundTasks, HTTPException, status, Depends
from pydantic import BaseModel, EmailStr, Field
from app.core.security import  hash_password, verify_password, create_access_token

from app.modules.auth.deps import get_current_user

from app.core.config import DATABASE_URL, DEBUG
from app.notifications.email import send_email

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)

class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)

class loginRequest(BaseModel):
    email:EmailStr
    password:str

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)

class ForgotPasswordRequest(BaseModel):
    email: EmailStr


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body:SignupRequest):
    password_hash = hash_password(body.password)
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id",(body.email, password_hash),)
                user_id = cur.fetchone()[0]
    except psycopg.errors.UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered"
        )
    return {"id":str(user_id), "email":body.email}

@router.post("/login")
def login(body:loginRequest):
    with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id,password_hash FROM users WHERE email =%s", (body.email,))
            row = cur.fetchone()

    if row is None or not verify_password(body.password, row[1]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    return {"access_token": create_access_token(row[0]), "token_type": "bearer"}

@router.get("/me")
def me(current_user: dict = Depends(get_current_user)):
    return current_user

def reset_email_body(token: str) -> str:
    return (
        "Someone asked to reset the password for your PaySplit account.\n\n"
        f"Your reset token: {token}\n\n"
        "Send it with your new password to POST /auth/reset-password. "
        "It expires in 30 minutes and works once.\n"
        "If you did not ask for this, ignore this email; your password has not changed."
    )


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordRequest, background: BackgroundTasks):
    with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE email = %s", (body.email,))
            row = cur.fetchone()

            if row is not None:
                token = secrets.token_urlsafe(32)
                expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
                cur.execute(
                    "INSERT INTO password_reset_tokens (user_id, token_hash, expires_at) "
                    "VALUES (%s, %s, %s)",
                    (row[0], _hash_token(token), expires_at),
                )
                # Sent after the response, so a registered email does not answer
                # more slowly than an unknown one. Only the token's hash is stored.
                background.add_task(
                    send_email, body.email, "Reset your PaySplit password", reset_email_body(token)
                )
                if DEBUG:
                    logger.info("DEBUG password reset token: %s", token)

    return {"message": "If that email is registered, a reset link has been sent."}


@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest):
    invalid = HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Invalid or expired token",
    )

    with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, user_id, expires_at, used FROM password_reset_tokens "
                "WHERE token_hash = %s",
                (_hash_token(body.token),),
            )
            row = cur.fetchone()

            if row is None:
                raise invalid
            token_id, user_id, expires_at, used = row
            if used or expires_at < datetime.now(timezone.utc):
                raise invalid

            cur.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(body.new_password), user_id),
            )
            cur.execute(
                "UPDATE password_reset_tokens SET used = true WHERE id = %s",
                (token_id,),
            )

    return {"message": "Password has been reset."}
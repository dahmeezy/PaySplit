import psycopg
from fastapi import APIRouter,HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from app.core.security import hash_password

from app.core.config import DATABASE_URL

router = APIRouter(prefix="/auth", tags=["auth"])

class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)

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


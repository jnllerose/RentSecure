import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from .. import auth
from ..database import get_db
from ..schemas import TokenOut, UserLogin, UserRegister

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _normalize_phone(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: sqlite3.Connection = Depends(get_db)):
    phone = _normalize_phone(payload.phone)
    existing = db.execute("SELECT 1 FROM users WHERE phone_no = ?", (phone,)).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phone number already registered",
        )
    cursor = db.execute(
        "INSERT INTO users (full_name, phone_no, password) VALUES (?, ?, ?)",
        (payload.full_name, phone, auth.hash_password(payload.password)),
    )
    db.commit()
    return TokenOut(access_token=auth.create_access_token(cursor.lastrowid))


@router.post("/login", response_model=TokenOut)
def login(payload: UserLogin, db: sqlite3.Connection = Depends(get_db)):
    phone = _normalize_phone(payload.phone)
    row = db.execute(
        "SELECT user_id, password FROM users WHERE phone_no = ?", (phone,)
    ).fetchone()
    if row is None or not auth.verify_password(payload.password, row["password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone number or password",
        )
    return TokenOut(access_token=auth.create_access_token(row["user_id"]))

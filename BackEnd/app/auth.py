"""Password hashing, JWT, and refresh-token auth for the RentSecure API."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import RefreshToken, User

_ph = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except Exception:
        return False


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=config.jwt_expiry_minutes()),
    }
    return jwt.encode(payload, config.jwt_secret(), algorithm="HS256")


def decode_access_token(token: str, db: Session) -> dict | None:
    """Validate a raw JWT access token and return the user dict, or None."""
    try:
        payload = jwt.decode(
            token, config.jwt_secret(), algorithms=["HS256"]
        )
        user_id = int(payload["sub"])
    except Exception:
        return None
    user = db.get(User, user_id)
    if user is None:
        return None
    return {
        "user_id": user.user_id,
        "full_name": user.full_name,
        "phone_no": user.phone_no,
    }


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> dict:
    """FastAPI dependency: require a valid Bearer token and return the user row."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    user = decode_access_token(credentials.credentials, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    return user


# ---------------------------------------------------------------------------
# Refresh tokens (opaque, hashed at rest, rotated on use)
# ---------------------------------------------------------------------------
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _refresh_expiry() -> str:
    return (
        datetime.now(timezone.utc)
        + timedelta(days=config.jwt_refresh_expiry_days())
    ).isoformat()


def create_refresh_token(db: Session, user_id: int) -> str:
    token = secrets.token_urlsafe(48)
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=_hash_token(token),
            expires_at=_refresh_expiry(),
        )
    )
    db.commit()
    return token


def rotate_refresh_token(db: Session, token: str) -> tuple[int, str]:
    """Validate a refresh token, revoke it, and issue a fresh one."""
    rt = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == _hash_token(token))
        .first()
    )
    if rt is None or rt.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )
    if datetime.fromisoformat(rt.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )
    rt.revoked_at = datetime.now(timezone.utc).isoformat()
    new_token = secrets.token_urlsafe(48)
    db.add(
        RefreshToken(
            user_id=rt.user_id,
            token_hash=_hash_token(new_token),
            expires_at=_refresh_expiry(),
        )
    )
    db.commit()
    return rt.user_id, new_token


def revoke_refresh_token(db: Session, token: str) -> None:
    rt = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == _hash_token(token))
        .first()
    )
    if rt is not None and rt.revoked_at is None:
        rt.revoked_at = datetime.now(timezone.utc).isoformat()
        db.commit()

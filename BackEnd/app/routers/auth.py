from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..limiter import limiter
from ..models import User
from ..schemas import RefreshIn, TokenOut, UserLogin, UserRegister

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _normalize_phone(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def register(
    request: Request,
    payload: UserRegister,
    db: Session = Depends(get_db),
):
    phone = _normalize_phone(payload.phone)
    if db.query(User).filter(User.phone_no == phone).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phone number already registered",
        )
    user = User(
        full_name=payload.full_name,
        phone_no=phone,
        password=auth.hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenOut(
        access_token=auth.create_access_token(user.user_id),
        refresh_token=auth.create_refresh_token(db, user.user_id),
    )


@router.post("/login", response_model=TokenOut)
@limiter.limit("10/minute")
def login(request: Request, payload: UserLogin, db: Session = Depends(get_db)):
    phone = _normalize_phone(payload.phone)
    user = db.query(User).filter(User.phone_no == phone).first()
    if user is None or not auth.verify_password(payload.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone number or password",
        )
    return TokenOut(
        access_token=auth.create_access_token(user.user_id),
        refresh_token=auth.create_refresh_token(db, user.user_id),
    )


@router.post("/refresh", response_model=TokenOut)
@limiter.limit("60/minute")
def refresh(request: Request, payload: RefreshIn, db: Session = Depends(get_db)):
    user_id, new_refresh = auth.rotate_refresh_token(db, payload.refresh_token)
    return TokenOut(
        access_token=auth.create_access_token(user_id),
        refresh_token=new_refresh,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute")
def logout(request: Request, payload: RefreshIn, db: Session = Depends(get_db)):
    auth.revoke_refresh_token(db, payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

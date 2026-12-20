from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import User
from ..schemas import TokenOut, UserLogin, UserRegister

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _normalize_phone(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: Session = Depends(get_db)):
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
    return TokenOut(access_token=auth.create_access_token(user.user_id))


@router.post("/login", response_model=TokenOut)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    phone = _normalize_phone(payload.phone)
    user = db.query(User).filter(User.phone_no == phone).first()
    if user is None or not auth.verify_password(payload.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone number or password",
        )
    return TokenOut(access_token=auth.create_access_token(user.user_id))

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import PushToken
from ..schemas import PushTokenIn

router = APIRouter(
    prefix="/api/push-tokens",
    tags=["notifications"],
    dependencies=[Depends(auth.get_current_user)],
)


@router.post("", status_code=status.HTTP_201_CREATED)
def register_push_token(
    payload: PushTokenIn,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Save or refresh the mobile app's Expo push token for the signed-in user."""
    now = datetime.now(timezone.utc).isoformat()
    existing = db.query(PushToken).filter(PushToken.token == payload.token).first()
    if existing is not None:
        existing.user_id = user["user_id"]
        existing.platform = payload.platform
        existing.updated_at = now
    else:
        db.add(
            PushToken(
                user_id=user["user_id"],
                token=payload.token,
                platform=payload.platform,
                created_at=now,
                updated_at=now,
            )
        )
    db.commit()
    return {"registered": True}


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def unregister_push_token(
    payload: PushTokenIn,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Remove a push token on sign-out."""
    db.query(PushToken).filter(
        PushToken.token == payload.token,
        PushToken.user_id == user["user_id"],
    ).delete()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

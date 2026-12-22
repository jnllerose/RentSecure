from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db, get_service_user_id
from ..models import BroadcastEvent
from ..schemas import EventCreate, EventOut, EventType, EventUpdate

router = APIRouter(
    prefix="/api/events",
    tags=["events"],
    dependencies=[Depends(auth.get_current_user)],
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_out(event: BroadcastEvent) -> EventOut:
    return EventOut(
        id=event.event_id,
        type=event.event_type,
        title=event.title or event.event_type,
        details=event.event_details or "",
        created_at=event.timestamp,
        image_url=event.image_url,
        video_url=event.video_url,
    )


def insert_events(db: Session, payloads: list[EventCreate]) -> list[EventOut]:
    events = []
    for payload in payloads:
        event = BroadcastEvent(
            user_id=get_service_user_id(db),
            server_name="RentSecure API",
            event_type=payload.type,
            title=payload.title,
            event_details=payload.details,
            image_url=payload.image_url,
            video_url=payload.video_url,
            timestamp=utc_now(),
        )
        db.add(event)
        events.append(event)
    db.commit()
    for event in events:
        db.refresh(event)
    return [_to_out(event) for event in events]


def insert_event(db: Session, payload: EventCreate) -> EventOut:
    return insert_events(db, [payload])[0]


def update_event(db: Session, event_id: int, payload: EventUpdate) -> EventOut | None:
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == get_service_user_id(db),
        )
        .first()
    )
    if event is None:
        return None
    if payload.details is not None:
        event.event_details = payload.details
    if payload.image_url is not None:
        event.image_url = payload.image_url
    if payload.video_url is not None:
        event.video_url = payload.video_url
    db.commit()
    db.refresh(event)
    return _to_out(event)


@router.get("", response_model=list[EventOut])
def list_events(
    type: EventType | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = db.query(BroadcastEvent).filter(
        BroadcastEvent.user_id == get_service_user_id(db)
    )
    if type:
        query = query.filter(BroadcastEvent.event_type == type)
    rows = query.order_by(BroadcastEvent.event_id.desc()).limit(limit).all()
    return [_to_out(r) for r in rows]


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate, db: Session = Depends(get_db)):
    return insert_event(db, payload)


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, db: Session = Depends(get_db)):
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == get_service_user_id(db),
        )
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return _to_out(event)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, db: Session = Depends(get_db)):
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == get_service_user_id(db),
        )
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    db.delete(event)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_events(db: Session = Depends(get_db)):
    db.query(BroadcastEvent).filter(
        BroadcastEvent.user_id == get_service_user_id(db)
    ).delete()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

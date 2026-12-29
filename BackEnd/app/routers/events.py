import asyncio
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db, get_service_user_id
from ..models import BroadcastEvent, DeviceState
from ..schemas import EventCreate, EventOut, EventType, EventUpdate
from .settings import read_settings

router = APIRouter(
    prefix="/api/events",
    tags=["events"],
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
        acknowledged_at=event.acknowledged_at,
    )


def insert_events(
    db: Session, payloads: list[EventCreate], user_id: int | None = None
) -> list[EventOut]:
    target_uid = user_id if user_id is not None else get_service_user_id(db)
    events = []
    for payload in payloads:
        event = BroadcastEvent(
            user_id=target_uid,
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


def insert_event(
    db: Session, payload: EventCreate, user_id: int | None = None
) -> EventOut:
    return insert_events(db, [payload], user_id=user_id)[0]


def _allowed_user_ids(db: Session, user_id: int | None) -> list[int]:
    svc = get_service_user_id(db)
    if user_id is None or user_id == svc:
        return [svc]
    return [user_id, svc]


def update_event(
    db: Session, event_id: int, payload: EventUpdate, user_id: int | None = None
) -> EventOut | None:
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id.in_(_allowed_user_ids(db, user_id)),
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


def ack_event_record(
    db: Session, event_id: int, user_id: int | None = None
) -> EventOut | None:
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id.in_(_allowed_user_ids(db, user_id)),
        )
        .first()
    )
    if event is None:
        return None
    if not event.acknowledged_at:
        event.acknowledged_at = utc_now()
        db.commit()
        db.refresh(event)
    return _to_out(event)


def get_event_record(
    db: Session, event_id: int, user_id: int | None = None
) -> EventOut | None:
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id.in_(_allowed_user_ids(db, user_id)),
        )
        .first()
    )
    return _to_out(event) if event is not None else None


@router.get("", response_model=list[EventOut])
def list_events(
    type: EventType | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(BroadcastEvent).filter(
        BroadcastEvent.user_id == user["user_id"]
    )
    if type:
        query = query.filter(BroadcastEvent.event_type == type)
    rows = query.order_by(BroadcastEvent.event_id.desc()).limit(limit).all()
    return [_to_out(r) for r in rows]


@router.post(
    "",
    response_model=EventOut,
    status_code=status.HTTP_201_CREATED,
)
def create_event(
    payload: EventCreate,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    return insert_event(db, payload, user_id=user["user_id"])


@router.get("/{event_id}", response_model=EventOut)
def get_event(
    event_id: int,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == user["user_id"],
        )
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return _to_out(event)


@router.post("/{event_id}/ack", response_model=EventOut)
def acknowledge_event(
    event_id: int,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Mark an event acknowledged ('I'm safe') to silence buzzer & halt SMS escalation."""
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == user["user_id"],
        )
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    now = utc_now()
    if not event.acknowledged_at:
        event.acknowledged_at = now
    state = db.get(DeviceState, 1)
    if state is not None:
        state.silence_requested_at = now
        state.alarm_active = False
    db.commit()
    db.refresh(event)
    return _to_out(event)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: int,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == user["user_id"],
        )
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    db.delete(event)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_events(
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    db.query(BroadcastEvent).filter(
        BroadcastEvent.user_id == user["user_id"]
    ).delete()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.websocket("/ws")
async def events_ws(websocket: WebSocket, token: str = Query(default="")):
    """Stream newly created Intrusion / Voice SOS events to connected apps."""
    db_gen = get_db()
    db = next(db_gen)
    try:
        user = auth.decode_access_token(token, db) if token else None
        if user is None:
            await websocket.close(code=1008)
            return
        uid = user["user_id"]
        latest = (
            db.query(BroadcastEvent.event_id)
            .filter(BroadcastEvent.user_id == uid)
            .order_by(BroadcastEvent.event_id.desc())
            .first()
        )
        last_id = latest[0] if latest else 0
    finally:
        try:
            next(db_gen, None)
        except Exception:
            pass

    await websocket.accept()
    try:
        while True:
            await asyncio.sleep(0.5)
            db_gen = get_db()
            db = next(db_gen)
            try:
                rows = (
                    db.query(BroadcastEvent)
                    .filter(
                        BroadcastEvent.user_id == uid,
                        BroadcastEvent.event_id > last_id,
                    )
                    .order_by(BroadcastEvent.event_id.asc())
                    .all()
                )
                cfg = read_settings(db) if rows else None
                for row in rows:
                    last_id = row.event_id
                    if row.event_type == "Intrusion" and cfg and cfg.intrusion_alerts:
                        await websocket.send_json(_to_out(row).model_dump())
                    elif row.event_type == "Voice SOS" and cfg and cfg.voice_sos_alerts:
                        await websocket.send_json(_to_out(row).model_dump())
            finally:
                try:
                    next(db_gen, None)
                except Exception:
                    pass
    except WebSocketDisconnect:
        return
    except Exception:
        return

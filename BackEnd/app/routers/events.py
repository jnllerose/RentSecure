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
from ..models import BroadcastEvent
from ..schemas import EventCreate, EventOut, EventType, EventUpdate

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


def ack_event_record(db: Session, event_id: int) -> EventOut | None:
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
    if not event.acknowledged_at:
        event.acknowledged_at = utc_now()
        db.commit()
        db.refresh(event)
    return _to_out(event)


def get_event_record(db: Session, event_id: int) -> EventOut | None:
    event = (
        db.query(BroadcastEvent)
        .filter(
            BroadcastEvent.event_id == event_id,
            BroadcastEvent.user_id == get_service_user_id(db),
        )
        .first()
    )
    return _to_out(event) if event is not None else None


@router.get("", response_model=list[EventOut], dependencies=[Depends(auth.get_current_user)])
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


@router.post(
    "",
    response_model=EventOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth.get_current_user)],
)
def create_event(payload: EventCreate, db: Session = Depends(get_db)):
    return insert_event(db, payload)


@router.get("/{event_id}", response_model=EventOut, dependencies=[Depends(auth.get_current_user)])
def get_event(event_id: int, db: Session = Depends(get_db)):
    out = get_event_record(db, event_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return out


@router.post("/{event_id}/ack", response_model=EventOut, dependencies=[Depends(auth.get_current_user)])
def acknowledge_event(event_id: int, db: Session = Depends(get_db)):
    """Mark an event acknowledged ('I'm safe') to halt SMS escalation."""
    out = ack_event_record(db, event_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return out


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(auth.get_current_user)])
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


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(auth.get_current_user)])
def clear_events(db: Session = Depends(get_db)):
    db.query(BroadcastEvent).filter(
        BroadcastEvent.user_id == get_service_user_id(db)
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
        svc_uid = get_service_user_id(db)
        latest = (
            db.query(BroadcastEvent.event_id)
            .filter(BroadcastEvent.user_id == svc_uid)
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
                        BroadcastEvent.user_id == svc_uid,
                        BroadcastEvent.event_id > last_id,
                    )
                    .order_by(BroadcastEvent.event_id.asc())
                    .all()
                )
                for row in rows:
                    last_id = row.event_id
                    if row.event_type in ("Intrusion", "Voice SOS"):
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

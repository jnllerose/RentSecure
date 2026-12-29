import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from .. import auth, config, push, storage
from ..database import get_db
from ..limiter import limiter
from ..models import Contact, Device, DeviceState
from ..schemas import (
    ContactOut,
    DeviceConfigOut,
    DeviceStatusOut,
    DoorStatusIn,
    EventBatchIn,
    EventCreate,
    EventOut,
    EventUpdate,
    FirmwareOut,
    HeartbeatIn,
    HeartbeatOut,
    ModeOut,
    ModeUpdate,
    PresignUploadIn,
    PresignUploadOut,
)
from .events import (
    ack_event_record,
    get_event_record,
    insert_event,
    insert_events,
    update_event,
)
from .settings import read_settings

router = APIRouter(prefix="/api", tags=["device"])


def require_device(
    x_device_id: str | None = Header(default=None),
    x_device_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """The Raspberry Pi sends X-Device-Id + X-Device-Key (provisioned per device)."""
    if not x_device_id or not x_device_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing device credentials",
        )
    device = db.get(Device, x_device_id)
    if device is None or not auth.verify_password(x_device_key, device.secret_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid device credentials",
        )
    return {
        "device_id": device.device_id,
        "owner_user_id": device.owner_user_id,
        "name": device.name,
    }


def _get_or_create_state(db: Session) -> DeviceState:
    state = db.get(DeviceState, 1)
    if state is None:
        state = DeviceState(id=1)
        db.add(state)
    return state


# ---------- Security mode (app sets it, device reads it) ----------
@router.get(
    "/mode", response_model=ModeOut, dependencies=[Depends(auth.get_current_user)]
)
def get_mode(db: Session = Depends(get_db)):
    state = db.get(DeviceState, 1)
    return ModeOut(mode=state.mode if state else None)


@router.put(
    "/mode", response_model=ModeOut, dependencies=[Depends(auth.get_current_user)]
)
def set_mode(payload: ModeUpdate, db: Session = Depends(get_db)):
    state = _get_or_create_state(db)
    state.mode = payload.mode
    db.commit()
    return ModeOut(mode=payload.mode)


# ---------- Device status (app reads it) ----------
def _build_device_status(state: DeviceState | None) -> DeviceStatusOut:
    last_seen = state.last_seen if state else None
    if last_seen is None:
        st = "Unknown"
    else:
        age = (
            datetime.now(timezone.utc) - datetime.fromisoformat(last_seen)
        ).total_seconds()
        st = "Online" if age <= config.offline_after_seconds() else "Offline"
    return DeviceStatusOut(
        status=st,
        last_seen=last_seen,
        firmware=state.firmware if state else None,
        mode=state.mode if state else None,
        door_open=state.door_open if state else None,
        door_updated_at=state.door_updated_at if state else None,
        alarm_active=bool(state.alarm_active) if (state and state.alarm_active is not None) else False,
    )


@router.get(
    "/device/status",
    response_model=DeviceStatusOut,
    dependencies=[Depends(auth.get_current_user)],
)
def device_status(db: Session = Depends(get_db)):
    state = db.get(DeviceState, 1)
    return _build_device_status(state)


@router.post(
    "/device/silence",
    response_model=DeviceStatusOut,
    dependencies=[Depends(auth.get_current_user)],
)
def silence_device_alarm(db: Session = Depends(get_db)):
    """Request the Pi to immediately silence an active buzzer/siren."""
    state = _get_or_create_state(db)
    state.silence_requested_at = datetime.now(timezone.utc).isoformat()
    state.alarm_active = False
    db.commit()
    return _build_device_status(state)


# ---------- Endpoints called by the Raspberry Pi (device credentials required) ----------
@router.post(
    "/device/heartbeat",
    response_model=HeartbeatOut,
    dependencies=[Depends(require_device)],
)
@limiter.limit("120/minute")
def heartbeat(request: Request, payload: HeartbeatIn, db: Session = Depends(get_db)):
    """Device check-in. Returns the mode & any pending silence command."""
    now = datetime.now(timezone.utc).isoformat()
    state = _get_or_create_state(db)
    state.last_seen = now
    if payload.firmware:
        state.firmware = payload.firmware
    if payload.door_open is not None:
        state.door_open = payload.door_open
        state.door_updated_at = now
    if payload.silenced:
        state.silence_requested_at = None
        state.alarm_active = False
    elif payload.alarm_active is not None:
        state.alarm_active = bool(payload.alarm_active)
        if not payload.alarm_active:
            state.silence_requested_at = None
    db.commit()
    return HeartbeatOut(
        mode=state.mode,
        silence_alarm=bool(state.silence_requested_at),
    )


@router.post(
    "/device/door",
    response_model=ModeOut,
    dependencies=[Depends(require_device)],
)
@limiter.limit("300/minute")
def report_door_status(request: Request, payload: DoorStatusIn, db: Session = Depends(get_db)):
    """Fast edge-triggered update when the reed sensor opens or closes."""
    now = datetime.now(timezone.utc).isoformat()
    state = _get_or_create_state(db)
    state.last_seen = now
    state.door_open = payload.door_open
    state.door_updated_at = now
    db.commit()
    return ModeOut(mode=state.mode)


@router.post(
    "/device/mode",
    response_model=ModeOut,
    dependencies=[Depends(require_device)],
)
@limiter.limit("120/minute")
def device_set_mode(request: Request, payload: ModeUpdate, db: Session = Depends(get_db)):
    """Device pushes a local mode change (e.g. owner face auto-disarm or BLE toggle)."""
    if payload.mode not in ("Home", "Away"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="mode must be 'Home' or 'Away'",
        )
    state = _get_or_create_state(db)
    state.last_seen = datetime.now(timezone.utc).isoformat()
    state.mode = payload.mode
    db.commit()
    return ModeOut(mode=state.mode)


@router.post(
    "/device/events",
    response_model=EventOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("60/minute")
def device_event(
    request: Request,
    payload: EventCreate,
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """Device reports an intrusion / voice SOS / status change."""
    state = _get_or_create_state(db)
    state.last_seen = datetime.now(timezone.utc).isoformat()
    out = insert_event(db, payload, user_id=device.get("owner_user_id"))
    cfg = read_settings(db)
    should_push = (
        (out.type == "Voice SOS" and cfg.voice_sos_alerts)
        or (out.type == "Intrusion" and cfg.intrusion_alerts)
    )
    if should_push:
        push.notify_event(
            db,
            event_id=out.id,
            event_type=out.type,
            title=out.title,
            details=out.details,
            owner_user_id=device.get("owner_user_id"),
        )
    return out


@router.get(
    "/device/config",
    response_model=DeviceConfigOut,
)
def device_config(
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """Return owner-scoped emergency contacts + alert settings for GSM SMS."""
    owner_uid = device.get("owner_user_id")
    if owner_uid is not None:
        rows = (
            db.query(Contact)
            .filter(Contact.user_id == owner_uid)
            .order_by(Contact.id.asc())
            .all()
        )
    else:
        rows = []
    contacts = [
        ContactOut(id=c.id, name=c.full_name, phone=c.contact_number)
        for c in rows
    ]
    return DeviceConfigOut(contacts=contacts, settings=read_settings(db))


@router.get(
    "/device/events/{event_id}",
    response_model=EventOut,
)
def device_get_event(
    event_id: int,
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """Pi checks whether an alert event was acknowledged in the app ('I'm safe')."""
    out = get_event_record(db, event_id, user_id=device.get("owner_user_id"))
    if out is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return out


@router.post(
    "/device/events/{event_id}/ack",
    response_model=EventOut,
)
def device_ack_event(
    event_id: int,
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """Pi marks an event acknowledged after receiving an 'OK' SMS reply."""
    out = ack_event_record(db, event_id, user_id=device.get("owner_user_id"))
    if out is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return out


@router.patch(
    "/device/events/{event_id}",
    response_model=EventOut,
)
@limiter.limit("60/minute")
def device_update_event(
    request: Request,
    event_id: int,
    payload: EventUpdate,
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """Device attaches a recorded video/snapshot or updated details to an existing event."""
    state = _get_or_create_state(db)
    state.last_seen = datetime.now(timezone.utc).isoformat()
    updated = update_event(db, event_id, payload, user_id=device.get("owner_user_id"))
    if updated is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return updated


@router.post(
    "/device/media/upload",
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/minute")
async def device_media_upload(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
    device: dict = Depends(require_device),
):
    """Direct media upload fallback when S3 is not configured."""
    owner = device.get("owner_user_id")
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Device is not bound to a user",
        )
    data = await request.body()
    if not data:
        raise HTTPException(status_code=400, detail="Empty media payload")
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Media file too large (max 25 MB)")
    safe_name = Path(filename).name
    object_key = f"users/{owner}/events/{uuid.uuid4().hex}/{safe_name}"
    if storage.is_enabled():
        ctype = request.headers.get("content-type") or "application/octet-stream"
        storage.put_object(object_key, data, ctype)
    else:
        storage.local_put_object(object_key, data)
    return {"object_key": object_key}


@router.get(
    "/device/firmware",
    response_model=FirmwareOut,
    dependencies=[Depends(require_device)],
)
def firmware_info():
    """Return the latest firmware version + download URL + checksum (if configured)."""
    version = config.firmware_version()
    url = config.firmware_url()
    sha = config.firmware_sha256()
    if not (version and url and sha):
        raise HTTPException(status_code=404, detail="No firmware available")
    return FirmwareOut(version=version, url=url, sha256=sha)


@router.post(
    "/device/media/presign",
    response_model=PresignUploadOut,
    dependencies=[Depends(require_device)],
)
@limiter.limit("30/minute")
def device_media_presign(
    request: Request,
    payload: PresignUploadIn,
    device: dict = Depends(require_device),
):
    """Return a presigned S3 PUT URL for a snapshot/video captured by the Pi."""
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    owner = device.get("owner_user_id")
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Device is not bound to a user",
        )
    safe_name = Path(payload.filename).name
    object_key = f"users/{owner}/events/{uuid.uuid4().hex}/{safe_name}"
    return storage.presign_upload(object_key, payload.content_type)


@router.post(
    "/device/events/batch",
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/minute")
def device_events_batch(
    request: Request,
    payload: EventBatchIn,
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """Flush a batch of buffered events (offline queue)."""
    state = _get_or_create_state(db)
    state.last_seen = datetime.now(timezone.utc).isoformat()
    created = insert_events(db, payload.events, user_id=device.get("owner_user_id"))
    for out in created:
        if out.type in ("Intrusion", "Voice SOS"):
            push.notify_event(
                db,
                event_id=out.id,
                event_type=out.type,
                title=out.title,
                details=out.details,
                owner_user_id=device.get("owner_user_id"),
            )
    return {"inserted": len(created)}

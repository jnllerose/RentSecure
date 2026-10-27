import hmac
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status

from .. import config
from ..database import get_db
from ..schemas import (
    DeviceStatusOut,
    EventCreate,
    EventOut,
    HeartbeatIn,
    ModeOut,
    ModeUpdate,
)
from .events import insert_event

router = APIRouter(prefix="/api", tags=["device"])


def require_device_key(x_api_key: str | None = Header(default=None)) -> None:
    """The Orange Pi must send the shared secret in the X-API-Key header."""
    expected = config.device_api_key()
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


# ---------- Security mode (app sets it, device reads it) ----------
@router.get("/mode", response_model=ModeOut)
def get_mode(db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT mode FROM device_state WHERE id = 1").fetchone()
    return ModeOut(mode=row["mode"] if row else None)


@router.put("/mode", response_model=ModeOut)
def set_mode(payload: ModeUpdate, db: sqlite3.Connection = Depends(get_db)):
    db.execute("UPDATE device_state SET mode = ? WHERE id = 1", (payload.mode,))
    db.commit()
    return ModeOut(mode=payload.mode)


# ---------- Device status (app reads it) ----------
@router.get("/device/status", response_model=DeviceStatusOut)
def device_status(db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        "SELECT last_seen, firmware, mode FROM device_state WHERE id = 1"
    ).fetchone()
    last_seen = row["last_seen"]
    if last_seen is None:
        state = "Unknown"
    else:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(last_seen)).total_seconds()
        state = "Online" if age <= config.offline_after_seconds() else "Offline"
    return DeviceStatusOut(
        status=state, last_seen=last_seen, firmware=row["firmware"], mode=row["mode"]
    )


# ---------- Endpoints called by the Orange Pi (API key required) ----------
@router.post(
    "/device/heartbeat",
    response_model=ModeOut,
    dependencies=[Depends(require_device_key)],
)
def heartbeat(payload: HeartbeatIn, db: sqlite3.Connection = Depends(get_db)):
    """Device check-in. Returns the mode the device should currently run in."""
    db.execute(
        "UPDATE device_state SET last_seen = ?, firmware = COALESCE(?, firmware) WHERE id = 1",
        (datetime.now(timezone.utc).isoformat(), payload.firmware),
    )
    db.commit()
    row = db.execute("SELECT mode FROM device_state WHERE id = 1").fetchone()
    return ModeOut(mode=row["mode"])


@router.post(
    "/device/events",
    response_model=EventOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_device_key)],
)
def device_event(payload: EventCreate, db: sqlite3.Connection = Depends(get_db)):
    """Device reports an intrusion / voice SOS / status change."""
    db.execute(
        "UPDATE device_state SET last_seen = ? WHERE id = 1",
        (datetime.now(timezone.utc).isoformat(),),
    )
    return insert_event(db, payload)

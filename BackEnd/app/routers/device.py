import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status

from .. import auth, config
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


def require_device(
    x_device_id: str | None = Header(default=None),
    x_device_key: str | None = Header(default=None),
    db: sqlite3.Connection = Depends(get_db),
) -> dict:
    """The Raspberry Pi sends X-Device-Id + X-Device-Key (provisioned per device)."""
    if not x_device_id or not x_device_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing device credentials",
        )
    row = db.execute(
        "SELECT device_id, secret_hash, owner_user_id, name FROM devices "
        "WHERE device_id = ?",
        (x_device_id,),
    ).fetchone()
    if row is None or not auth.verify_password(x_device_key, row["secret_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid device credentials",
        )
    return {
        "device_id": row["device_id"],
        "owner_user_id": row["owner_user_id"],
        "name": row["name"],
    }


# ---------- Security mode (app sets it, device reads it) ----------
@router.get("/mode", response_model=ModeOut, dependencies=[Depends(auth.get_current_user)])
def get_mode(db: sqlite3.Connection = Depends(get_db)):
    row = db.execute("SELECT mode FROM device_state WHERE id = 1").fetchone()
    return ModeOut(mode=row["mode"] if row else None)


@router.put("/mode", response_model=ModeOut, dependencies=[Depends(auth.get_current_user)])
def set_mode(payload: ModeUpdate, db: sqlite3.Connection = Depends(get_db)):
    db.execute("UPDATE device_state SET mode = ? WHERE id = 1", (payload.mode,))
    db.commit()
    return ModeOut(mode=payload.mode)


# ---------- Device status (app reads it) ----------
@router.get("/device/status", response_model=DeviceStatusOut, dependencies=[Depends(auth.get_current_user)])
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
    dependencies=[Depends(require_device)],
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
    dependencies=[Depends(require_device)],
)
def device_event(payload: EventCreate, db: sqlite3.Connection = Depends(get_db)):
    """Device reports an intrusion / voice SOS / status change."""
    db.execute(
        "UPDATE device_state SET last_seen = ? WHERE id = 1",
        (datetime.now(timezone.utc).isoformat(),),
    )
    return insert_event(db, payload)

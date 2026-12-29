import json

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import Device, DeviceState
from ..schemas import DeviceOut, DeviceRegister, FaceProfile

router = APIRouter(prefix="/api/devices", tags=["devices"])


def parse_face_profiles(device: Device) -> list[FaceProfile]:
    if device.face_profiles:
        try:
            raw = json.loads(device.face_profiles)
            if isinstance(raw, list):
                return [FaceProfile(**item) for item in raw]
        except Exception:
            pass
    if device.face_status == "trained" and device.face_label:
        return [
            FaceProfile(
                name=device.face_label,
                image_count=device.face_image_count or 0,
            )
        ]
    return []


def _to_out(device: Device) -> DeviceOut:
    return DeviceOut(
        device_id=device.device_id,
        name=device.name,
        owner_user_id=device.owner_user_id,
        created_at=device.created_at,
        face_status=device.face_status,
        face_image_count=device.face_image_count,
        face_label=device.face_label,
        face_updated_at=device.face_updated_at,
        registered_faces=parse_face_profiles(device),
    )


@router.post("", response_model=DeviceOut, status_code=status.HTTP_201_CREATED)
def register_device(
    payload: DeviceRegister,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Bind an existing device (device_id + secret generated on the Pi)."""
    device_id = payload.device_id.strip()
    if db.get(Device, device_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Device already registered"
        )
    device = Device(
        device_id=device_id,
        secret_hash=auth.hash_password(payload.secret),
        owner_user_id=user["user_id"],
        name=payload.name.strip(),
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return _to_out(device)


@router.get("", response_model=list[DeviceOut])
def list_devices(
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Device)
        .filter(Device.owner_user_id == user["user_id"])
        .order_by(Device.created_at.asc())
        .all()
    )
    return [_to_out(d) for d in rows]


def _clear_shared_device_state(db: Session) -> None:
    """Reset runtime mode/door/alarm status on unbind/transfer without touching event history."""
    state = db.get(DeviceState, 1)
    if state is not None:
        state.mode = None
        state.door_open = None
        state.door_updated_at = None
        state.last_seen = None
        state.alarm_active = False
        state.silence_requested_at = None


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: str,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Unbind a device from the user account while preserving all historical events."""
    device = (
        db.query(Device)
        .filter(
            Device.device_id == device_id,
            Device.owner_user_id == user["user_id"],
        )
        .first()
    )
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        )
    db.delete(device)
    _clear_shared_device_state(db)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{device_id}/transfer")
def transfer_device(
    device_id: str,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Release device binding for ownership transfer without deleting event history."""
    device = (
        db.query(Device)
        .filter(
            Device.device_id == device_id,
            Device.owner_user_id == user["user_id"],
        )
        .first()
    )
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        )
    db.delete(device)
    _clear_shared_device_state(db)
    db.commit()
    return {"transferred": True, "device_id": device_id}

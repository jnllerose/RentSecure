from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import Device
from ..schemas import DeviceOut, DeviceRegister

router = APIRouter(prefix="/api/devices", tags=["devices"])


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
    return DeviceOut(
        device_id=device.device_id,
        name=device.name,
        owner_user_id=device.owner_user_id,
        created_at=device.created_at,
        face_status=device.face_status,
        face_image_count=device.face_image_count,
        face_label=device.face_label,
        face_updated_at=device.face_updated_at,
    )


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
    return [
        DeviceOut(
            device_id=d.device_id,
            name=d.name,
            owner_user_id=d.owner_user_id,
            created_at=d.created_at,
            face_status=d.face_status,
            face_image_count=d.face_image_count,
            face_label=d.face_label,
            face_updated_at=d.face_updated_at,
        )
        for d in rows
    ]


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: str,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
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
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

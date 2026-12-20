import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import Device
from ..schemas import DeviceOut, DeviceProvisioned, DeviceRegister

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.post("", response_model=DeviceProvisioned, status_code=status.HTTP_201_CREATED)
def provision_device(
    payload: DeviceRegister,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    device_id = uuid.uuid4().hex
    secret = secrets.token_urlsafe(32)
    device = Device(
        device_id=device_id,
        secret_hash=auth.hash_password(secret),
        owner_user_id=user["user_id"],
        name=payload.name.strip(),
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return DeviceProvisioned(
        secret=secret,
        device_id=device.device_id,
        name=device.name,
        owner_user_id=device.owner_user_id,
        created_at=device.created_at,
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

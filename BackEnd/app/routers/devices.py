import secrets
import sqlite3
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status

from .. import auth
from ..database import get_db
from ..schemas import DeviceOut, DeviceProvisioned, DeviceRegister

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.post("", response_model=DeviceProvisioned, status_code=status.HTTP_201_CREATED)
def provision_device(
    payload: DeviceRegister,
    user: dict = Depends(auth.get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    device_id = uuid.uuid4().hex
    secret = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO devices (device_id, secret_hash, owner_user_id, name) "
        "VALUES (?, ?, ?, ?)",
        (device_id, auth.hash_password(secret), user["user_id"], payload.name.strip()),
    )
    db.commit()
    row = db.execute(
        "SELECT device_id, name, owner_user_id, created_at FROM devices "
        "WHERE device_id = ?",
        (device_id,),
    ).fetchone()
    return DeviceProvisioned(secret=secret, **dict(row))


@router.get("", response_model=list[DeviceOut])
def list_devices(
    user: dict = Depends(auth.get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        "SELECT device_id, name, owner_user_id, created_at FROM devices "
        "WHERE owner_user_id = ? ORDER BY created_at ASC",
        (user["user_id"],),
    ).fetchall()
    return [DeviceOut(**dict(row)) for row in rows]


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: str,
    user: dict = Depends(auth.get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    cursor = db.execute(
        "DELETE FROM devices WHERE device_id = ? AND owner_user_id = ?",
        (device_id, user["user_id"]),
    )
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)

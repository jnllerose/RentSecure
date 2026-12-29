"""Face enrollment: capture → upload → train (laptop) → deploy back.

The Raspberry Pi uploads captured face images (device auth). The laptop
downloads them as a ZIP (user auth), trains the LBPH recognizer, uploads the
trained model, and the Pi downloads it (device auth).
"""
import asyncio
import base64
import io
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy.orm import Session

from .. import auth, storage
from ..database import get_db
from ..models import Device
from ..schemas import (
    FaceConfirmIn,
    FaceImageUploadIn,
    FaceImageUploadOut,
    FaceModelOut,
    FaceModelUploadIn,
    FacePreviewIn,
    FaceStatusIn,
    FaceStatusOut,
)
from .device import require_device
from .devices import parse_face_profiles

router = APIRouter(prefix="/api", tags=["face-enrollment"])

# Preview frames stored on the filesystem so they are shared across workers.
PREVIEW_DIR = Path(__file__).resolve().parents[2] / "previews"


def _clear_preview(owner_id: int) -> None:
    """Remove any cached face preview JPEG so a new session never shows a stale frame."""
    try:
        (PREVIEW_DIR / ("owner_%d.jpg" % owner_id)).unlink(missing_ok=True)
    except OSError:
        pass


def _require_owner(device: dict) -> int:
    owner = device.get("owner_user_id")
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Device is not bound to a user yet",
        )
    return owner


def _safe_label(value: str) -> str:
    value = value.strip()
    return re.sub(r"[^A-Za-z0-9_-]", "_", value) or "owner"


def _safe_filename(value: str) -> str:
    return Path(value).name


def _face_prefix(owner_id: int) -> str:
    return f"users/{owner_id}/faces/"


def _model_prefix(owner_id: int) -> str:
    return f"users/{owner_id}/face_model/"


@router.post(
    "/device/face-images",
    response_model=FaceImageUploadOut,
    status_code=status.HTTP_201_CREATED,
)
def upload_face_image(
    payload: FaceImageUploadIn,
    device: dict = Depends(require_device),
):
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    owner = _require_owner(device)
    try:
        data = base64.b64decode(payload.data, validate=True)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid base64 image data"
        )
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Empty image data"
        )
    object_key = (
        _face_prefix(owner) + f"{_safe_label(payload.name)}/{_safe_filename(payload.filename)}"
    )
    storage.put_object(object_key, data, "image/jpeg")
    return FaceImageUploadOut(object_key=object_key)


@router.get("/device/face-model", response_model=FaceModelOut)
def get_face_model(device: dict = Depends(require_device)):
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    owner = _require_owner(device)
    model = storage.get_object(_model_prefix(owner) + "face_recognizer.yml")
    labels = storage.get_object(_model_prefix(owner) + "face_labels.json")
    if model is None or labels is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No face model available yet"
        )
    return FaceModelOut(
        model=model.decode("utf-8", errors="replace"),
        labels=labels.decode("utf-8", errors="replace"),
    )


@router.get("/face-images")
def download_face_images(user: dict = Depends(auth.get_current_user)):
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    prefix = _face_prefix(user["user_id"])
    keys = storage.list_objects(prefix)
    if not keys:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No face images uploaded yet"
        )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for key in keys:
            data = storage.get_object(key)
            if data is None:
                continue
            zf.writestr(key[len(prefix):], data)
    buf.seek(0)
    return Response(
        content=buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="face_images.zip"'},
    )


@router.post("/face-model", status_code=status.HTTP_201_CREATED)
def upload_face_model(
    payload: FaceModelUploadIn,
    user: dict = Depends(auth.get_current_user),
):
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    prefix = _model_prefix(user["user_id"])
    storage.put_object(
        prefix + "face_recognizer.yml", payload.model.encode("utf-8"), "application/x-yaml"
    )
    storage.put_object(
        prefix + "face_labels.json", payload.labels.encode("utf-8"), "application/json"
    )
    return {"stored": True}


@router.post("/device/face-status", response_model=FaceStatusOut)
def report_face_status(
    payload: FaceStatusIn,
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """The Pi reports its on-device face-model training status."""
    row = db.get(Device, device["device_id"])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        )
    row.face_status = payload.status
    if payload.image_count is not None:
        row.face_image_count = payload.image_count
    if payload.faces is not None:
        row.face_profiles = json.dumps([f.model_dump() for f in payload.faces])
    if payload.cleared_delete:
        row.face_delete_target = None
    row.face_updated_at = datetime.now(timezone.utc).isoformat()
    db.commit()
    return FaceStatusOut(
        status=row.face_status,
        image_count=row.face_image_count,
        label=row.face_label,
        delete_face=row.face_delete_target,
        updated_at=row.face_updated_at,
    )


@router.get("/device/face-status", response_model=FaceStatusOut)
def get_face_status(
    device: dict = Depends(require_device),
    db: Session = Depends(get_db),
):
    """The Pi polls this to see if the app requested face enrollment."""
    row = db.get(Device, device["device_id"])
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return FaceStatusOut(
        status=row.face_status or "not_enrolled",
        image_count=row.face_image_count,
        label=row.face_label,
        delete_face=row.face_delete_target,
        updated_at=row.face_updated_at,
    )


@router.post("/face-enrollment", status_code=status.HTTP_202_ACCEPTED)
def start_face_enrollment(
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """App requests the device to open live preview for face enrollment."""
    device = (
        db.query(Device).filter(Device.owner_user_id == user["user_id"]).first()
    )
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No device registered")
    device.face_status = "pending"
    device.face_image_count = 0
    db.commit()
    _clear_preview(user["user_id"])
    return {"status": "pending", "device_id": device.device_id}


@router.post("/device/face-preview")
async def upload_face_preview(
    request: Request,
    device: dict = Depends(require_device),
):
    """The Pi streams a downscaled frame during capture so the app can show it."""
    owner = device.get("owner_user_id")
    if owner is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Device not bound")

    content_type = (request.headers.get("content-type") or "").lower()
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty preview")

    if "image/jpeg" in content_type or "application/octet-stream" in content_type:
        img_bytes = raw
    else:
        try:
            payload = FacePreviewIn.model_validate(json.loads(raw))
            img_bytes = base64.b64decode(payload.frame, validate=True)
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid preview payload")

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    target = PREVIEW_DIR / ("owner_%d.jpg" % owner)
    tmp = PREVIEW_DIR / ("owner_%d.jpg.%d.tmp" % (owner, os.getpid()))
    tmp.write_bytes(img_bytes)
    os.replace(tmp, target)
    return {"ok": True}


@router.get("/face-preview")
def get_face_preview(
    since: str | None = Query(default=None),
    user: dict = Depends(auth.get_current_user),
):
    """The app polls this for a live preview during face capture."""
    path = PREVIEW_DIR / ("owner_%d.jpg" % user["user_id"])
    if not path.exists():
        return {"frame": None, "updated_at": None, "unchanged": False}
    stat = path.stat()
    updated_at = str(stat.st_mtime_ns)
    if since is not None and since == updated_at:
        return {"frame": None, "updated_at": updated_at, "unchanged": True}
    return {
        "frame": base64.b64encode(path.read_bytes()).decode(),
        "updated_at": updated_at,
        "unchanged": False,
    }


@router.websocket("/face-preview/ws")
async def face_preview_ws(websocket: WebSocket, token: str = Query(default="")):
    """Push new face preview JPEG frames to the app with zero HTTP poll overhead."""
    from ..database import get_db

    db_gen = get_db()
    db = next(db_gen)
    try:
        user = auth.decode_access_token(token, db) if token else None
    finally:
        try:
            next(db_gen, None)
        except Exception:
            pass

    if user is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    path = PREVIEW_DIR / ("owner_%d.jpg" % user["user_id"])
    last_mtime = None
    try:
        while True:
            if path.exists():
                try:
                    mtime = path.stat().st_mtime_ns
                    if mtime != last_mtime:
                        data = path.read_bytes()
                        if data:
                            last_mtime = mtime
                            await websocket.send_json(
                                {
                                    "frame": base64.b64encode(data).decode(),
                                    "updated_at": str(mtime),
                                }
                            )
                except OSError:
                    pass
            await asyncio.sleep(0.04)
    except WebSocketDisconnect:
        return
    except Exception:
        return


@router.post("/face-enrollment/start", status_code=status.HTTP_202_ACCEPTED)
def start_face_collection(
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """App tells the device to start capturing faces (after live preview)."""
    device = (
        db.query(Device).filter(Device.owner_user_id == user["user_id"]).first()
    )
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No device registered")
    device.face_status = "capturing"
    device.face_image_count = 0
    db.commit()
    return {"status": "capturing", "device_id": device.device_id}


@router.post("/face-enrollment/confirm", status_code=status.HTTP_202_ACCEPTED)
def confirm_face_enrollment(
    payload: FaceConfirmIn,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """App supplies the person's name after capturing faces and triggers training."""
    device = (
        db.query(Device).filter(Device.owner_user_id == user["user_id"]).first()
    )
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No device registered")
    device.face_label = payload.name
    device.face_status = "training"
    db.commit()
    return {"status": "training", "device_id": device.device_id, "label": payload.name}


@router.post("/face-enrollment/cancel", status_code=status.HTTP_200_OK)
def cancel_face_enrollment(
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """App cancels an active preview/capture/naming flow."""
    device = (
        db.query(Device).filter(Device.owner_user_id == user["user_id"]).first()
    )
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No device registered")
    device.face_status = "not_enrolled"
    device.face_image_count = 0
    db.commit()
    _clear_preview(user["user_id"])
    return {"status": "not_enrolled", "device_id": device.device_id}


@router.delete("/face-enrollment/faces/{face_name}")
def delete_registered_face(
    face_name: str,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    """Remove a registered face by name and queue deletion/retrain on the Pi."""
    device = (
        db.query(Device).filter(Device.owner_user_id == user["user_id"]).first()
    )
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No device registered")
    current = parse_face_profiles(device)
    remaining = [f for f in current if f.name != face_name]
    if len(remaining) == len(current):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Face not found")
    device.face_profiles = json.dumps([f.model_dump() for f in remaining])
    device.face_delete_target = face_name
    device.face_image_count = sum(f.image_count for f in remaining)
    if not remaining:
        device.face_status = "not_enrolled"
        device.face_label = None
    elif device.face_label == face_name:
        device.face_label = remaining[0].name
    db.commit()
    return {"registered_faces": [f.model_dump() for f in remaining]}

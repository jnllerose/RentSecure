import mimetypes
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse

from .. import auth, storage
from ..schemas import PresignDownloadOut, PresignUploadIn, PresignUploadOut

router = APIRouter(
    prefix="/api/uploads",
    tags=["uploads"],
)


@router.post(
    "/presign",
    response_model=PresignUploadOut,
    dependencies=[Depends(auth.get_current_user)],
)
def presign_upload(
    payload: PresignUploadIn,
    user: dict = Depends(auth.get_current_user),
):
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    safe_name = Path(payload.filename).name
    object_key = f"users/{user['user_id']}/events/{uuid.uuid4().hex}/{safe_name}"
    return storage.presign_upload(object_key, payload.content_type)


@router.get(
    "/presign",
    response_model=PresignDownloadOut,
    dependencies=[Depends(auth.get_current_user)],
)
def presign_download(
    request: Request,
    key: str = Query(min_length=1, max_length=500),
    user: dict = Depends(auth.get_current_user),
):
    if storage.is_enabled():
        if not key.startswith(f"users/{user['user_id']}/"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden"
            )
        return {"url": storage.presign_download(key), "object_key": key}
    if storage.local_resolve(key) is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    if not key.startswith(f"users/{user['user_id']}/"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden"
        )
    url = storage.sign_local_url(str(request.base_url), key)
    return {"url": url, "object_key": key}


@router.get("/file")
def serve_local_file(
    key: str = Query(min_length=1, max_length=500),
    exp: int = Query(...),
    sig: str = Query(min_length=32, max_length=128),
):
    """Serve a locally stored event snapshot/video using a short-lived HMAC signature."""
    if not storage.verify_local_signature(key, exp, sig):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired media signature"
        )
    path = storage.local_resolve(key)
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    media_type, _ = mimetypes.guess_type(str(path))
    return FileResponse(path, media_type=media_type or "application/octet-stream")

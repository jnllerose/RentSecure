import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, status

from .. import auth, storage
from ..schemas import PresignDownloadOut, PresignUploadIn, PresignUploadOut

router = APIRouter(
    prefix="/api/uploads",
    tags=["uploads"],
    dependencies=[Depends(auth.get_current_user)],
)


@router.post("/presign", response_model=PresignUploadOut)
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


@router.get("/presign", response_model=PresignDownloadOut)
def presign_download(
    key: str = Query(min_length=1, max_length=500),
    user: dict = Depends(auth.get_current_user),
):
    if not storage.is_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 storage is not configured",
        )
    if not key.startswith(f"users/{user['user_id']}/"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden"
        )
    return {"url": storage.presign_download(key), "object_key": key}

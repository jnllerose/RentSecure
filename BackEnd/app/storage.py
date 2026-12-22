"""S3 storage (with local-disk fallback) for event media.

boto3 is imported lazily so dev/test environments without AWS credentials
still start fine — S3 presign endpoints stay disabled until S3_BUCKET is set,
while direct device media upload/download falls back to local disk storage.
"""
import hashlib
import hmac
import time
from pathlib import Path

from . import config


def is_enabled() -> bool:
    return bool(config.s3_bucket())


def local_put_object(object_key: str, data: bytes) -> Path:
    root = config.media_dir().resolve()
    dest = (root / object_key).resolve()
    if root not in dest.parents:
        raise ValueError("Invalid media path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def local_resolve(object_key: str) -> Path | None:
    root = config.media_dir().resolve()
    target = (root / object_key).resolve()
    if root not in target.parents or not target.is_file():
        return None
    return target


def _sign_token(object_key: str, exp: int) -> str:
    msg = f"{object_key}:{exp}".encode("utf-8")
    return hmac.new(config.jwt_secret().encode("utf-8"), msg, hashlib.sha256).hexdigest()


def sign_local_url(base_url: str, object_key: str, expires: int = 3600) -> str:
    from urllib.parse import urlencode

    exp = int(time.time()) + expires
    sig = _sign_token(object_key, exp)
    qs = urlencode({"key": object_key, "exp": exp, "sig": sig})
    return f"{base_url.rstrip('/')}/api/uploads/file?{qs}"


def verify_local_signature(object_key: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    expected = _sign_token(object_key, exp)
    return hmac.compare_digest(expected, sig)


def _client():
    import boto3

    return boto3.client("s3", region_name=config.s3_region())


def presign_upload(object_key: str, content_type: str, expires: int = 300) -> dict:
    client = _client()
    url = client.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": config.s3_bucket(),
            "Key": object_key,
            "ContentType": content_type,
        },
        ExpiresIn=expires,
    )
    return {"url": url, "object_key": object_key, "expires_in": expires}


def presign_download(object_key: str, expires: int = 3600) -> str:
    client = _client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": config.s3_bucket(), "Key": object_key},
        ExpiresIn=expires,
    )


def put_object(
    object_key: str, data: bytes, content_type: str = "application/octet-stream"
) -> None:
    client = _client()
    client.put_object(
        Bucket=config.s3_bucket(), Key=object_key, Body=data, ContentType=content_type
    )


def get_object(object_key: str) -> bytes | None:
    client = _client()
    try:
        return client.get_object(Bucket=config.s3_bucket(), Key=object_key)["Body"].read()
    except client.exceptions.NoSuchKey:
        return None


def list_objects(prefix: str) -> list[str]:
    client = _client()
    keys: list[str] = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=config.s3_bucket(), Prefix=prefix):
        for obj in page.get("Contents", []):
            keys.append(obj["Key"])
    return keys

"""S3 storage for event media via presigned URLs.

boto3 is imported lazily so dev/test environments without AWS credentials
still start fine — media features are simply disabled until S3_BUCKET is set.
"""
from . import config


def is_enabled() -> bool:
    return bool(config.s3_bucket())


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

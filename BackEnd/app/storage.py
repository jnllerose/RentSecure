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

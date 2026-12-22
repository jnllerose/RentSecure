import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATABASE_DIR = BACKEND_DIR.parent / "database"


def _load_dotenv() -> None:
    """Tiny .env loader so no extra dependency is needed."""
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


def database_path() -> str:
    configured_path = os.environ.get("DATABASE_PATH")
    if configured_path is None:
        return str(DATABASE_DIR / "contacts.db")

    path = Path(configured_path)
    if not path.is_absolute():
        path = BACKEND_DIR / path
    return str(path)


def database_url() -> str:
    """SQLAlchemy URL. Defaults to SQLite; set DATABASE_URL for PostgreSQL."""
    configured = os.environ.get("DATABASE_URL")
    if configured:
        return configured
    return f"sqlite:///{database_path()}"


def cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "*")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def offline_after_seconds() -> int:
    return int(os.environ.get("DEVICE_OFFLINE_AFTER_SECONDS", "60"))


def jwt_secret() -> str:
    return os.environ.get("JWT_SECRET", "change-me")


def jwt_expiry_minutes() -> int:
    # 7 days by default; the app auto-refreshes via the refresh token when it
    # does expire, so this mainly avoids churn during normal use/testing.
    return int(os.environ.get("JWT_EXPIRY_MINUTES", "10080"))


def jwt_refresh_expiry_days() -> int:
    return int(os.environ.get("JWT_REFRESH_EXPIRY_DAYS", "30"))


def s3_bucket() -> str | None:
    return os.environ.get("S3_BUCKET") or None


def s3_region() -> str:
    return os.environ.get("S3_REGION", "ap-northeast-1")


def media_dir() -> Path:
    configured = os.environ.get("MEDIA_DIR")
    if configured:
        return Path(configured)
    return BACKEND_DIR / "media"


def firmware_version() -> str | None:
    return os.environ.get("FIRMWARE_VERSION") or None


def firmware_url() -> str | None:
    return os.environ.get("FIRMWARE_URL") or None


def firmware_sha256() -> str | None:
    return os.environ.get("FIRMWARE_SHA256") or None


def validate_security() -> None:
    """Fail fast if security-critical settings are misconfigured."""
    problems = []
    secret = jwt_secret()
    if len(secret) < 32:
        problems.append(
            "JWT_SECRET must be at least 32 characters (got %d). Generate one with: "
            'python3 -c "import secrets; print(secrets.token_urlsafe(48))"' % len(secret)
        )
    if problems:
        raise RuntimeError(
            "Security configuration error:\n- " + "\n- ".join(problems)
        )

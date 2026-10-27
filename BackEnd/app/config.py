import os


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
    return os.environ.get("DATABASE_PATH", "rentsecure_backend.db")


def device_api_key() -> str:
    return os.environ.get("DEVICE_API_KEY", "change-me")


def cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "*")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def offline_after_seconds() -> int:
    return int(os.environ.get("DEVICE_OFFLINE_AFTER_SECONDS", "60"))

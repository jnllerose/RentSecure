"""SQLAlchemy engine/session setup and database initialization."""
import secrets
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from . import config
from .models import Base, DeviceState, User

SERVICE_PHONE = "__rentsecure_api__"

_engine = None
_SessionLocal = None


def _get_engine():
    global _engine
    if _engine is None:
        url = config.database_url()
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=connect_args, future=True)
    return _engine


def _get_session_local():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=_get_engine(), autoflush=False, autocommit=False
        )
    return _SessionLocal


def _migrate_missing_columns(engine) -> None:
    """Safely add new columns to existing DBs even if Alembic wasn't run manually."""
    inspector = inspect(engine)
    migrations = {
        "device_state": [
            ("door_open", "BOOLEAN"),
            ("door_updated_at", "VARCHAR"),
            ("alarm_active", "BOOLEAN"),
            ("silence_requested_at", "VARCHAR"),
        ],
        "broadcasts_events": [
            ("video_url", "VARCHAR"),
            ("acknowledged_at", "VARCHAR"),
        ],
        "devices": [
            ("face_label", "VARCHAR"),
            ("face_profiles", "TEXT"),
            ("face_delete_target", "VARCHAR"),
        ],
        "contacts": [
            ("user_id", "INTEGER"),
        ],
    }
    with engine.begin() as conn:
        for table, cols in migrations.items():
            if not inspector.has_table(table):
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for col_name, col_type in cols:
                if col_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")
                    )


def init_db() -> None:
    if config.database_url().startswith("sqlite"):
        Path(config.database_path()).parent.mkdir(parents=True, exist_ok=True)
    engine = _get_engine()
    Base.metadata.create_all(engine)
    _migrate_missing_columns(engine)
    with _get_session_local()() as db:
        _ensure_service_user(db)
        _ensure_device_state(db)
        db.commit()


def _ensure_service_user(db: Session) -> int:
    user = db.query(User).filter(User.phone_no == SERVICE_PHONE).first()
    if user is not None:
        return user.user_id
    # Internal service user is never logged in via the API; store an opaque secret.
    user = User(
        full_name="RentSecure API",
        phone_no=SERVICE_PHONE,
        password=secrets.token_urlsafe(32),
    )
    db.add(user)
    db.flush()
    return user.user_id


def _ensure_device_state(db: Session) -> None:
    if db.get(DeviceState, 1) is None:
        db.add(DeviceState(id=1))


def get_service_user_id(db: Session) -> int:
    user = db.query(User).filter(User.phone_no == SERVICE_PHONE).first()
    if user is None:
        raise RuntimeError("RentSecure API database user has not been initialized")
    return user.user_id


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one SQLAlchemy session per request."""
    db = _get_session_local()()
    try:
        yield db
    finally:
        db.close()


def reset_db() -> None:
    """Dispose and clear the cached engine/session (used by tests to switch DBs)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None

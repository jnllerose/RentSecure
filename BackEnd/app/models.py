"""SQLAlchemy ORM models for RentSecure."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, ForeignKey, Integer, String, Text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, autoincrement=True)
    full_name = Column(String, nullable=False)
    phone_no = Column(String, nullable=False, unique=True, index=True)
    password = Column(String, nullable=False)
    created_at = Column(String, default=_utc_now)


class Contact(Base):
    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=True, index=True)
    full_name = Column(String, nullable=False)
    contact_number = Column(String, nullable=False)
    created_at = Column(String, default=_utc_now)
    updated_at = Column(String, nullable=True)


class BroadcastEvent(Base):
    __tablename__ = "broadcasts_events"

    event_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    server_name = Column(String, nullable=True)
    event_type = Column(String, nullable=False)
    title = Column(String, nullable=False, default="")
    event_details = Column(Text, nullable=True)
    image_url = Column(String, nullable=True)
    video_url = Column(String, nullable=True)
    acknowledged_at = Column(String, nullable=True)
    timestamp = Column(String, nullable=True)


class AppSetting(Base):
    __tablename__ = "app_settings"

    setting_key = Column(String, primary_key=True)
    setting_value = Column(String, nullable=False)


class DeviceState(Base):
    __tablename__ = "device_state"

    id = Column(Integer, primary_key=True)
    last_seen = Column(String, nullable=True)
    firmware = Column(String, nullable=True)
    mode = Column(String, nullable=True)
    door_open = Column(Boolean, nullable=True)
    door_updated_at = Column(String, nullable=True)
    alarm_active = Column(Boolean, nullable=True)
    silence_requested_at = Column(String, nullable=True)


class Device(Base):
    __tablename__ = "devices"

    device_id = Column(String, primary_key=True)
    secret_hash = Column(String, nullable=False)
    owner_user_id = Column(Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    name = Column(String, nullable=False, default="")
    created_at = Column(String, default=_utc_now)
    face_status = Column(String, nullable=True)  # not_enrolled / pending / capturing / in_progress / collected / training / trained / failed
    face_image_count = Column(Integer, nullable=True)
    face_label = Column(String, nullable=True)
    face_profiles = Column(Text, nullable=True)  # JSON list of {"name": str, "image_count": int}
    face_delete_target = Column(String, nullable=True)
    face_updated_at = Column(String, nullable=True)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    token_hash = Column(String, nullable=False, unique=True, index=True)
    expires_at = Column(String, nullable=False)
    created_at = Column(String, default=_utc_now)
    revoked_at = Column(String, nullable=True)


class PushToken(Base):
    __tablename__ = "push_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True)
    token = Column(String, nullable=False, unique=True, index=True)
    platform = Column(String, nullable=False, default="android")
    created_at = Column(String, default=_utc_now)
    updated_at = Column(String, default=_utc_now)

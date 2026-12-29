import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

EventType = Literal["Intrusion", "Voice SOS", "Device Status"]
SecurityMode = Literal["Home", "Away"]
FaceStatus = Literal[
    "not_enrolled",
    "pending",
    "capturing",
    "in_progress",
    "collected",
    "training",
    "trained",
    "failed",
]


# ---------- Events ----------
class EventCreate(BaseModel):
    type: EventType
    title: str = Field(min_length=1, max_length=200)
    details: str = Field(default="", max_length=2000)
    image_url: str | None = Field(default=None, max_length=500)
    video_url: str | None = Field(default=None, max_length=500)


class EventUpdate(BaseModel):
    details: str | None = Field(default=None, max_length=2000)
    image_url: str | None = Field(default=None, max_length=500)
    video_url: str | None = Field(default=None, max_length=500)


class EventOut(BaseModel):
    id: int
    type: EventType
    title: str
    details: str
    created_at: str
    image_url: str | None = None
    video_url: str | None = None
    acknowledged_at: str | None = None


class EventBatchIn(BaseModel):
    events: list[EventCreate] = Field(min_length=1, max_length=500)


# ---------- Contacts ----------
class ContactBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=40)

    @field_validator("name", "phone")
    @classmethod
    def strip_value(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        if not re.fullmatch(r"\+?[0-9 ().-]+", value):
            raise ValueError("phone number contains invalid characters")
        # Same rule as the mobile app: 7-15 digits.
        digits = [c for c in value if c.isdigit()]
        if not 7 <= len(digits) <= 15:
            raise ValueError("phone number must contain 7 to 15 digits")
        return value


class ContactCreate(ContactBase):
    pass


class ContactUpdate(ContactBase):
    pass


class ContactOut(BaseModel):
    id: int
    name: str
    phone: str


# ---------- Settings ----------
class SettingsOut(BaseModel):
    intrusion_alerts: bool
    voice_sos_alerts: bool
    device_sounds: bool
    snapshot_alerts: bool
    acknowledgment_seconds: int


class SettingsUpdate(BaseModel):
    intrusion_alerts: bool | None = None
    voice_sos_alerts: bool | None = None
    device_sounds: bool | None = None
    snapshot_alerts: bool | None = None
    acknowledgment_seconds: int | None = Field(default=None, ge=5, le=300)


# ---------- Mode ----------
class ModeOut(BaseModel):
    mode: SecurityMode | None


class HeartbeatOut(BaseModel):
    mode: SecurityMode | None
    silence_alarm: bool = False


class ModeUpdate(BaseModel):
    mode: SecurityMode | None


# ---------- Device ----------
class DeviceStatusOut(BaseModel):
    status: Literal["Online", "Offline", "Unknown"]
    last_seen: str | None
    firmware: str | None
    mode: SecurityMode | None
    door_open: bool | None = None
    door_updated_at: str | None = None
    alarm_active: bool | None = None


class HeartbeatIn(BaseModel):
    firmware: str | None = Field(default=None, max_length=50)
    door_open: bool | None = None
    alarm_active: bool | None = None
    silenced: bool = False


class DoorStatusIn(BaseModel):
    door_open: bool


class FirmwareOut(BaseModel):
    version: str
    url: str
    sha256: str


# ---------- Auth ----------
class UserRegister(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name", "phone")
    @classmethod
    def strip_value(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        digits = [c for c in value if c.isdigit()]
        if not 7 <= len(digits) <= 15:
            raise ValueError("phone number must contain 7 to 15 digits")
        return value


class UserLogin(BaseModel):
    phone: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=512)


# ---------- Uploads (S3 presigned) ----------
class PresignUploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(default="image/jpeg", max_length=100)


class PresignUploadOut(BaseModel):
    url: str
    object_key: str
    expires_in: int


class PresignDownloadOut(BaseModel):
    url: str
    object_key: str


# ---------- Devices ----------
class DeviceRegister(BaseModel):
    device_id: str = Field(min_length=8, max_length=64)
    secret: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=100)


class FaceProfile(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    image_count: int = Field(default=0, ge=0)


class DeviceOut(BaseModel):
    device_id: str
    name: str
    owner_user_id: int | None = None
    created_at: str | None = None
    face_status: str | None = None
    face_image_count: int | None = None
    face_label: str | None = None
    face_updated_at: str | None = None
    registered_faces: list[FaceProfile] = []


# ---------- Face enrollment ----------
class FaceImageUploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    filename: str = Field(min_length=1, max_length=255)
    data: str = Field(min_length=1)  # base64-encoded image bytes


class FaceImageUploadOut(BaseModel):
    object_key: str


class FaceModelUploadIn(BaseModel):
    model: str = Field(min_length=1)  # face_recognizer.yml contents
    labels: str = Field(min_length=1)  # face_labels.json contents


class FaceModelOut(BaseModel):
    model: str
    labels: str


class FaceStatusIn(BaseModel):
    status: FaceStatus
    image_count: int | None = Field(default=None, ge=0)
    faces: list[FaceProfile] | None = None
    cleared_delete: bool = False


class FaceStatusOut(BaseModel):
    status: str
    image_count: int | None = None
    label: str | None = None
    delete_face: str | None = None
    updated_at: str | None = None


class FaceConfirmIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class FacePreviewIn(BaseModel):
    frame: str = Field(min_length=1)  # base64-encoded downscaled JPEG


# ---------- Push Notifications & Device Config ----------
class PushTokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=255)
    platform: str = Field(default="android", max_length=32)


class DeviceConfigOut(BaseModel):
    contacts: list[ContactOut]
    settings: SettingsOut

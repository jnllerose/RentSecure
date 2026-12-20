import sqlite3

from fastapi import APIRouter, Depends

from .. import auth
from ..database import get_db
from ..schemas import SettingsOut, SettingsUpdate

router = APIRouter(
    prefix="/api/settings",
    tags=["settings"],
    dependencies=[Depends(auth.get_current_user)],
)

# Keys stored in the shared DATABASE app_settings table.
DEFAULTS: dict[str, str] = {
    "intrusion_alerts": "true",
    "voice_sos_alerts": "true",
    "device_sounds": "true",
    "snapshot_alerts": "true",
    "acknowledgment_seconds": "30",
}
BOOL_KEYS = {"intrusion_alerts", "voice_sos_alerts", "device_sounds", "snapshot_alerts"}


def read_settings(db: sqlite3.Connection) -> SettingsOut:
    values = dict(DEFAULTS)
    for row in db.execute("SELECT setting_key, setting_value FROM app_settings"):
        if row["setting_key"] in values:
            values[row["setting_key"]] = row["setting_value"]
    parsed: dict[str, bool | int] = {}
    for key, raw in values.items():
        parsed[key] = raw.lower() == "true" if key in BOOL_KEYS else int(raw)
    return SettingsOut(**parsed)


@router.get("", response_model=SettingsOut)
def get_settings(db: sqlite3.Connection = Depends(get_db)):
    return read_settings(db)


@router.put("", response_model=SettingsOut)
def update_settings(payload: SettingsUpdate, db: sqlite3.Connection = Depends(get_db)):
    for key, value in payload.model_dump(exclude_none=True).items():
        stored = str(value).lower() if isinstance(value, bool) else str(value)
        db.execute(
            "INSERT OR REPLACE INTO app_settings (setting_key, setting_value) VALUES (?, ?)",
            (key, stored),
        )
    db.commit()
    return read_settings(db)

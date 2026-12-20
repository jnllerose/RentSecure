from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import AppSetting
from ..schemas import SettingsOut, SettingsUpdate

router = APIRouter(
    prefix="/api/settings",
    tags=["settings"],
    dependencies=[Depends(auth.get_current_user)],
)

DEFAULTS: dict[str, str] = {
    "intrusion_alerts": "true",
    "voice_sos_alerts": "true",
    "device_sounds": "true",
    "snapshot_alerts": "true",
    "acknowledgment_seconds": "30",
}
BOOL_KEYS = {"intrusion_alerts", "voice_sos_alerts", "device_sounds", "snapshot_alerts"}


def read_settings(db: Session) -> SettingsOut:
    values = dict(DEFAULTS)
    for row in db.query(AppSetting).all():
        if row.setting_key in values:
            values[row.setting_key] = row.setting_value
    parsed: dict[str, bool | int] = {}
    for key, raw in values.items():
        parsed[key] = raw.lower() == "true" if key in BOOL_KEYS else int(raw)
    return SettingsOut(**parsed)


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return read_settings(db)


@router.put("", response_model=SettingsOut)
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    for key, value in payload.model_dump(exclude_none=True).items():
        stored = str(value).lower() if isinstance(value, bool) else str(value)
        setting = db.get(AppSetting, key)
        if setting is None:
            db.add(AppSetting(setting_key=key, setting_value=stored))
        else:
            setting.setting_value = stored
    db.commit()
    return read_settings(db)

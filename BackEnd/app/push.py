"""Expo Push Notification dispatcher for RentSecure security alerts."""

import json
import threading
import urllib.request

from sqlalchemy.orm import Session

from .models import PushToken
from .routers.settings import read_settings

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


def _send_expo_messages(messages: list[dict]) -> None:
    if not messages:
        return
    try:
        req = urllib.request.Request(
            EXPO_PUSH_URL,
            data=json.dumps(messages).encode("utf-8"),
            method="POST",
        )
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json")
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            resp.read()
    except Exception as e:
        print("[push] Expo push send failed:", e)


def notify_event(
    db: Session,
    event_id: int,
    event_type: str,
    title: str,
    details: str,
    owner_user_id: int | None = None,
) -> int:
    """Queue Expo push notifications for Intrusion / Voice SOS if enabled in settings."""
    if event_type not in ("Intrusion", "Voice SOS"):
        return 0

    settings = read_settings(db)
    if event_type == "Intrusion" and not settings.intrusion_alerts:
        return 0
    if event_type == "Voice SOS" and not settings.voice_sos_alerts:
        return 0

    query = db.query(PushToken)
    if owner_user_id is not None:
        query = query.filter(PushToken.user_id == owner_user_id)
    tokens = [row.token for row in query.all() if row.token]
    if not tokens:
        return 0

    body = details.strip() or (
        "Unregistered person detected at your rental door."
        if event_type == "Intrusion"
        else "Emergency voice SOS phrase detected."
    )
    messages = [
        {
            "to": tok,
            "sound": "default",
            "priority": "high",
            "channelId": "security-alerts",
            "title": f"RentSecure Alert: {event_type}",
            "body": f"{title} — {body}" if title and title != event_type else body,
            "data": {"event_id": event_id, "type": event_type},
        }
        for tok in tokens
    ]
    threading.Thread(target=_send_expo_messages, args=(messages,), daemon=True).start()
    return len(messages)

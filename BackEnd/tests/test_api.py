import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def test_backend_default_uses_database_folder(monkeypatch):
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    from app import config

    expected = Path(__file__).resolve().parents[2] / "database" / "contacts.db"
    assert Path(config.database_path()) == expected


def test_schema_creates_contacts_table_without_extra_contact_fields(tmp_path, monkeypatch):
    database_path = tmp_path / "contacts.db"
    monkeypatch.setenv("DATABASE_PATH", str(database_path))

    from app.database import init_db, reset_db

    reset_db()
    init_db()

    with closing(sqlite3.connect(database_path)) as db:
        columns = [
            row[1] for row in db.execute("PRAGMA table_info(contacts)").fetchall()
        ]
    assert columns == [
        "id",
        "user_id",
        "full_name",
        "contact_number",
        "created_at",
        "updated_at",
    ]


def test_security_requires_long_jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    from app import config

    with pytest.raises(RuntimeError):
        config.validate_security()


class AuthedClient:
    """Wraps TestClient and adds the Bearer token to requests that don't supply headers."""

    def __init__(self, client, headers):
        self._client = client
        self._headers = headers

    def _request(self, method, *args, **kwargs):
        kwargs.setdefault("headers", self._headers)
        return getattr(self._client, method)(*args, **kwargs)

    def get(self, *a, **kw):
        return self._request("get", *a, **kw)

    def post(self, *a, **kw):
        return self._request("post", *a, **kw)

    def put(self, *a, **kw):
        return self._request("put", *a, **kw)

    def patch(self, *a, **kw):
        return self._request("patch", *a, **kw)

    def delete(self, *a, **kw):
        return self._request("delete", *a, **kw)


@pytest.fixture()
def client(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("DATABASE_PATH", tmp.name)
    monkeypatch.setenv("DEVICE_API_KEY", "test-key")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-0123456789-0123456789-0123456789")
    from app.database import reset_db

    reset_db()
    from app.limiter import limiter

    limiter.reset()
    from app.main import app

    with TestClient(app) as raw:
        reg = raw.post(
            "/api/auth/register",
            json={"full_name": "Test User", "phone": "09123456789", "password": "password123"},
        )
        assert reg.status_code == 201, reg.text
        token = reg.json()["access_token"]
        yield AuthedClient(raw, {"Authorization": f"Bearer {token}"})
    os.unlink(tmp.name)


@pytest.fixture()
def device_headers(client):
    device_id = "testdeviceid123"
    secret = "test-device-secret-123"
    r = client.post(
        "/api/devices",
        json={"device_id": device_id, "secret": secret, "name": "Test Device"},
    )
    assert r.status_code == 201, r.text
    return {"X-Device-Id": device_id, "X-Device-Key": secret}


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["version"] == "1.0.0"
    assert body["uptime_seconds"] >= 0


def test_metrics(client):
    body = client.get("/metrics").json()
    assert body["users"] >= 1
    assert body["devices"] >= 0
    assert body["events"] >= 0
    assert body["uptime_seconds"] >= 0


def test_auth_register_login_and_duplicate(client):
    # The fixture already registered 09123456789; a duplicate must conflict.
    dup = client.post(
        "/api/auth/register",
        json={"full_name": "Another", "phone": "09123456789", "password": "password123"},
    )
    assert dup.status_code == 409

    # Login with the fixture's credentials returns a token.
    ok = client.post(
        "/api/auth/login",
        json={"phone": "09123456789", "password": "password123"},
    )
    assert ok.status_code == 200 and ok.json()["access_token"]

    # Wrong password is rejected.
    bad = client.post(
        "/api/auth/login",
        json={"phone": "09123456789", "password": "wrong-password"},
    )
    assert bad.status_code == 401


def test_refresh_token_flow(client):
    r = client.post(
        "/api/auth/login",
        json={"phone": "09123456789", "password": "password123"},
    )
    assert r.status_code == 200
    tokens = r.json()
    assert tokens["access_token"] and tokens["refresh_token"]

    refreshed = client.post(
        "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # The old refresh token was rotated away.
    assert (
        client.post(
            "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        ).status_code
        == 401
    )

    # Logout revokes the current refresh token.
    assert (
        client.post(
            "/api/auth/logout", json={"refresh_token": new_tokens["refresh_token"]}
        ).status_code
        == 204
    )
    assert (
        client.post(
            "/api/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]}
        ).status_code
        == 401
    )


def test_firmware_404_when_not_configured(client, device_headers):
    r = client.get("/api/device/firmware", headers=device_headers)
    assert r.status_code == 404


def test_uploads_require_s3_config(client):
    assert (
        client.post("/api/uploads/presign", json={"filename": "x.jpg"}).status_code
        == 503
    )
    assert (
        client.get(
            "/api/uploads/presign", params={"key": "users/1/events/x.jpg"}
        ).status_code
        == 503
    )


def test_face_enrollment_requires_s3_config(client, device_headers):
    assert (
        client.post(
            "/api/device/face-images",
            json={"name": "owner", "filename": "a.jpg", "data": "AAAA"},
            headers=device_headers,
        ).status_code
        == 503
    )
    assert client.get("/api/face-images").status_code == 503
    assert client.get("/api/device/face-model", headers=device_headers).status_code == 503


def test_face_enrollment_round_trip(client, device_headers, monkeypatch):
    import base64 as b64

    from app import storage

    store = {}

    def fake_put(key, data, content_type=None):
        store[key] = data

    def fake_get(key):
        return store.get(key)

    def fake_list(prefix):
        return [k for k in store if k.startswith(prefix)]

    monkeypatch.setattr(storage, "is_enabled", lambda: True)
    monkeypatch.setattr(storage, "put_object", fake_put)
    monkeypatch.setattr(storage, "get_object", fake_get)
    monkeypatch.setattr(storage, "list_objects", fake_list)

    img = b64.b64encode(b"fake-jpeg-bytes").decode()

    up = client.post(
        "/api/device/face-images",
        json={"name": "owner", "filename": "owner_1.jpg", "data": img},
        headers=device_headers,
    )
    assert up.status_code == 201, up.text

    dl = client.get("/api/face-images")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"
    assert b"owner_1.jpg" in dl.content

    mu = client.post(
        "/api/face-model",
        json={"model": "opencv-lbph-model", "labels": '{"0": "owner"}'},
    )
    assert mu.status_code == 201

    dm = client.get("/api/device/face-model", headers=device_headers)
    assert dm.status_code == 200
    assert dm.json()["model"] == "opencv-lbph-model"
    assert dm.json()["labels"] == '{"0": "owner"}'


def test_device_reports_face_status(client, device_headers):
    r = client.post(
        "/api/device/face-status",
        json={"status": "in_progress"},
        headers=device_headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "in_progress"

    r = client.post(
        "/api/device/face-status",
        json={"status": "trained", "image_count": 25},
        headers=device_headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "trained"
    assert r.json()["image_count"] == 25

    devices = client.get("/api/devices").json()
    assert devices[0]["face_status"] == "trained"
    assert devices[0]["face_image_count"] == 25


def test_device_media_presign_requires_s3(client, device_headers):
    assert (
        client.post(
            "/api/device/media/presign",
            json={"filename": "snap.jpg", "content_type": "image/jpeg"},
            headers=device_headers,
        ).status_code
        == 503
    )


def test_device_events_batch(client, device_headers):
    r = client.post(
        "/api/device/events/batch",
        json={
            "events": [
                {"type": "Intrusion", "title": "Door opened", "details": "test"},
                {"type": "Device Status", "title": "Online", "details": "test"},
            ]
        },
        headers=device_headers,
    )
    assert r.status_code == 201
    assert r.json()["inserted"] == 2

    events = client.get("/api/events").json()
    assert len(events) == 2
    assert {e["type"] for e in events} == {"Intrusion", "Device Status"}


def test_devices_register_list_and_delete(client):
    r = client.post(
        "/api/devices",
        json={"device_id": "frontdoor1", "secret": "secret-123", "name": "Front Door"},
    )
    assert r.status_code == 201
    d = r.json()
    assert d["device_id"] == "frontdoor1" and d["name"] == "Front Door"
    assert d["owner_user_id"] is not None

    # Duplicate registration conflicts.
    assert (
        client.post(
            "/api/devices",
            json={"device_id": "frontdoor1", "secret": "another-secret", "name": "X"},
        ).status_code
        == 409
    )

    listed = client.get("/api/devices").json()
    assert any(dev["device_id"] == "frontdoor1" for dev in listed)

    assert client.delete("/api/devices/frontdoor1").status_code == 204
    assert client.delete("/api/devices/frontdoor1").status_code == 404


def test_unauthenticated_requests_are_rejected(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("DATABASE_PATH", tmp.name)
    monkeypatch.setenv("DEVICE_API_KEY", "test-key")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-0123456789-0123456789-0123456789")
    from app.database import reset_db

    reset_db()
    from app.main import app

    with TestClient(app) as raw:
        assert raw.get("/api/contacts").status_code == 401
        assert raw.get("/api/events").status_code == 401
        assert raw.get("/api/settings").status_code == 401
        assert raw.get("/api/mode").status_code == 401
    os.unlink(tmp.name)


def test_events_crud_and_filter(client):
    r = client.post("/api/events", json={"type": "Intrusion", "title": "Door", "details": "x"})
    assert r.status_code == 201
    event_id = r.json()["id"]
    client.post("/api/events", json={"type": "Voice SOS", "title": "Help"})
    assert len(client.get("/api/events").json()) == 2
    assert len(client.get("/api/events", params={"type": "Intrusion"}).json()) == 1
    assert client.delete(f"/api/events/{event_id}").status_code == 204
    assert client.get(f"/api/events/{event_id}").status_code == 404
    assert client.delete("/api/events").status_code == 204
    assert client.get("/api/events").json() == []


def test_api_records_use_database_folder_schema(client):
    event = client.post(
        "/api/events",
        json={"type": "Intrusion", "title": "Shared event", "details": "Door"},
    ).json()
    contact = client.post(
        "/api/contacts",
        json={"name": "Shared contact", "phone": "09123456789"},
    ).json()

    from app import config

    with closing(sqlite3.connect(config.database_path())) as db:
        db.row_factory = sqlite3.Row
        stored_event = db.execute(
            "SELECT title, event_details FROM broadcasts_events WHERE event_id = ?",
            (event["id"],),
        ).fetchone()
        stored_contact = db.execute(
            "SELECT full_name, contact_number FROM contacts WHERE id = ?",
            (contact["id"],),
        ).fetchone()
        assert stored_event["title"] == "Shared event"
        assert stored_event["event_details"] == "Door"
        assert stored_contact["full_name"] == "Shared contact"
        assert stored_contact["contact_number"] == "09123456789"


def test_event_rejects_bad_type(client):
    r = client.post("/api/events", json={"type": "Nope", "title": "x"})
    assert r.status_code == 422


def test_contacts_crud_validation_and_limit(client):
    assert client.post("/api/contacts", json={"name": "A", "phone": "123"}).status_code == 422
    assert client.post(
        "/api/contacts", json={"name": "A", "phone": "0912345abc"}
    ).status_code == 422
    r = client.post("/api/contacts", json={"name": " Mom ", "phone": "+63 912 345 6789"})
    assert r.status_code == 201 and r.json()["name"] == "Mom"
    cid = r.json()["id"]
    assert client.get("/api/contacts", params={"q": "912"}).json()[0]["id"] == cid
    assert client.get("/api/contacts", params={"q": "mom"}).json()[0]["id"] == cid
    assert client.get("/api/contacts", params={"q": "absent"}).json() == []
    assert client.get(
        "/api/contacts", params={"q": "' OR 1=1 --"}
    ).json() == []
    assert client.post(
        "/api/contacts", json={"name": "mom", "phone": "+639123456789"}
    ).status_code == 409
    r = client.put(f"/api/contacts/{cid}", json={"name": "Mama", "phone": "09123456789"})
    assert r.json()["name"] == "Mama"
    from app import config

    with closing(sqlite3.connect(config.database_path())) as db:
        updated_at = db.execute(
            "SELECT updated_at FROM contacts WHERE id = ?", (cid,)
        ).fetchone()[0]
    assert updated_at is not None
    for i in range(4):
        assert client.post("/api/contacts", json={"name": f"C{i}", "phone": "09123456789"}).status_code == 201
    assert client.post("/api/contacts", json={"name": "Extra", "phone": "09123456789"}).status_code == 409
    assert client.delete(f"/api/contacts/{cid}").status_code == 204
    assert client.put("/api/contacts/9999", json={"name": "X", "phone": "09123456789"}).status_code == 404


def test_contacts_persist_after_database_reinitialization(client):
    created = client.post(
        "/api/contacts",
        json={"name": "Persistent contact", "phone": "09123456789"},
    ).json()

    from app.database import init_db

    init_db()

    assert client.get(f"/api/contacts/{created['id']}").json()["name"] == "Persistent contact"


def test_settings_defaults_and_update(client):
    s = client.get("/api/settings").json()
    assert s["intrusion_alerts"] is True and s["acknowledgment_seconds"] == 30
    r = client.put("/api/settings", json={"device_sounds": False, "acknowledgment_seconds": 60})
    assert r.json()["device_sounds"] is False and r.json()["acknowledgment_seconds"] == 60
    assert client.get("/api/settings").json()["device_sounds"] is False
    assert client.put("/api/settings", json={"acknowledgment_seconds": 1}).status_code == 422


def test_mode_and_device_flow(client, device_headers):
    assert client.get("/api/mode").json() == {"mode": None}
    assert client.get("/api/device/status").json()["status"] == "Unknown"
    assert client.put("/api/mode", json={"mode": "Away"}).json() == {"mode": "Away"}

    # Device endpoints require per-device credentials
    assert client.post("/api/device/heartbeat", json={}).status_code == 401
    assert client.post(
        "/api/device/heartbeat", json={}, headers={"X-Device-Key": "bad"}
    ).status_code == 401

    hb = client.post("/api/device/heartbeat", json={"firmware": "1.0.2"}, headers=device_headers)
    assert hb.status_code == 200 and hb.json() == {"mode": "Away", "silence_alarm": False}
    status = client.get("/api/device/status").json()
    assert status["status"] == "Online" and status["firmware"] == "1.0.2"

    ev = client.post(
        "/api/device/events",
        json={"type": "Intrusion", "title": "Door opened", "details": "front door"},
        headers=device_headers,
    )
    assert ev.status_code == 201
    assert client.get("/api/events").json()[0]["title"] == "Door opened"


def test_device_goes_offline(client, device_headers, monkeypatch):
    client.post("/api/device/heartbeat", json={}, headers=device_headers)
    monkeypatch.setenv("DEVICE_OFFLINE_AFTER_SECONDS", "-1")
    assert client.get("/api/device/status").json()["status"] == "Offline"


def test_door_status_via_heartbeat_and_endpoint(client, device_headers):
    assert client.get("/api/device/status").json()["door_open"] is None

    hb = client.post(
        "/api/device/heartbeat",
        json={"firmware": "1.0.3", "door_open": True},
        headers=device_headers,
    )
    assert hb.status_code == 200
    st = client.get("/api/device/status").json()
    assert st["door_open"] is True
    assert st["door_updated_at"] is not None

    door = client.post(
        "/api/device/door",
        json={"door_open": False},
        headers=device_headers,
    )
    assert door.status_code == 200
    assert client.get("/api/device/status").json()["door_open"] is False


def test_fast_face_preview_raw_jpeg_and_since(client, device_headers, tmp_path, monkeypatch):
    from app.routers import face

    monkeypatch.setattr(face, "PREVIEW_DIR", tmp_path / "previews")
    jpeg_bytes = b"\xff\xd8\xff\xe0fake-jpeg-data\xff\xd9"

    up = client.post(
        "/api/device/face-preview",
        content=jpeg_bytes,
        headers={**device_headers, "Content-Type": "image/jpeg"},
    )
    assert up.status_code == 200

    first = client.get("/api/face-preview").json()
    assert first["unchanged"] is False
    assert first["frame"] is not None
    assert first["updated_at"] is not None

    second = client.get(
        "/api/face-preview", params={"since": first["updated_at"]}
    ).json()
    assert second["unchanged"] is True
    assert second["frame"] is None

    # Starting a new enrollment clears any stale cached preview frame on disk
    assert client.post("/api/face-enrollment").status_code == 202
    after_start = client.get("/api/face-preview").json()
    assert after_start["frame"] is None
    assert after_start["updated_at"] is None

    # Upload a fresh frame then cancel -> cache is cleared again
    assert client.post(
        "/api/device/face-preview",
        content=jpeg_bytes,
        headers={**device_headers, "Content-Type": "image/jpeg"},
    ).status_code == 200
    assert client.get("/api/face-preview").json()["frame"] is not None
    assert client.post("/api/face-enrollment/cancel").status_code == 200
    assert client.get("/api/face-preview").json()["frame"] is None


def test_local_media_upload_and_event_video_patch(client, device_headers, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    video_bytes = b"\x00\x00\x00\x18ftypmp42fake-mp4"

    up = client.post(
        "/api/device/media/upload",
        params={"filename": "intrusion_1.mp4"},
        content=video_bytes,
        headers={**device_headers, "Content-Type": "video/mp4"},
    )
    assert up.status_code == 201
    object_key = up.json()["object_key"]

    ev = client.post(
        "/api/device/events",
        json={"type": "Intrusion", "title": "Unregistered person", "details": "recording"},
        headers=device_headers,
    )
    assert ev.status_code == 201
    event_id = ev.json()["id"]

    patched = client.patch(
        f"/api/device/events/{event_id}",
        json={"video_url": object_key, "details": "8s clip attached"},
        headers=device_headers,
    )
    assert patched.status_code == 200
    assert patched.json()["video_url"] == object_key
    assert patched.json()["details"] == "8s clip attached"

    dl_meta = client.get("/api/uploads/presign", params={"key": object_key})
    assert dl_meta.status_code == 200
    dl_url = dl_meta.json()["url"]
    assert "/api/uploads/file?" in dl_url

    # Strip scheme+host for TestClient relative request
    path_and_query = "/" + dl_url.split("/", 3)[3]
    file_resp = client.get(path_and_query)
    assert file_resp.status_code == 200
    assert file_resp.content == video_bytes

    # Tampered signature is rejected
    bad_resp = client.get(path_and_query + "0")
    assert bad_resp.status_code == 403


def test_face_enrollment_live_count_and_post_capture_naming(client, device_headers):
    start = client.post("/api/face-enrollment")
    assert start.status_code == 202
    assert start.json()["status"] == "pending"

    col = client.post("/api/face-enrollment/start")
    assert col.status_code == 202
    assert col.json()["status"] == "capturing"

    # Pi reports incremental progress then collected
    p1 = client.post(
        "/api/device/face-status",
        json={"status": "in_progress", "image_count": 12},
        headers=device_headers,
    )
    assert p1.status_code == 200
    assert p1.json()["image_count"] == 12

    p2 = client.post(
        "/api/device/face-status",
        json={"status": "collected", "image_count": 50},
        headers=device_headers,
    )
    assert p2.status_code == 200
    assert p2.json()["status"] == "collected"

    # User enters the person's name after capturing
    conf = client.post("/api/face-enrollment/confirm", json={"name": "Edimar"})
    assert conf.status_code == 202
    assert conf.json()["status"] == "training"
    assert conf.json()["label"] == "Edimar"

    pi_status = client.get("/api/device/face-status", headers=device_headers).json()
    assert pi_status["status"] == "training"
    assert pi_status["label"] == "Edimar"

    # Cancel resets state cleanly
    cancel = client.post("/api/face-enrollment/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "not_enrolled"


def test_registered_faces_list_and_delete(client, device_headers):
    r = client.post(
        "/api/device/face-status",
        json={
            "status": "trained",
            "image_count": 80,
            "faces": [
                {"name": "Edimar", "image_count": 50},
                {"name": "owner", "image_count": 30},
            ],
        },
        headers=device_headers,
    )
    assert r.status_code == 200

    devs = client.get("/api/devices").json()
    assert devs[0]["registered_faces"] == [
        {"name": "Edimar", "image_count": 50},
        {"name": "owner", "image_count": 30},
    ]

    deleted = client.delete("/api/face-enrollment/faces/owner")
    assert deleted.status_code == 200
    assert deleted.json()["registered_faces"] == [{"name": "Edimar", "image_count": 50}]

    pi_status = client.get("/api/device/face-status", headers=device_headers).json()
    assert pi_status["delete_face"] == "owner"

    ack = client.post(
        "/api/device/face-status",
        json={
            "status": "trained",
            "image_count": 50,
            "faces": [{"name": "Edimar", "image_count": 50}],
            "cleared_delete": True,
        },
        headers=device_headers,
    )
    assert ack.status_code == 200
    assert ack.json()["delete_face"] is None


def test_face_preview_websocket(client, device_headers, tmp_path, monkeypatch):
    from app.routers import face

    monkeypatch.setattr(face, "PREVIEW_DIR", tmp_path / "previews")
    token = client._headers["Authorization"].split(" ", 1)[1]
    jpeg_bytes = b"\xff\xd8\xff\xe0ws-preview\xff\xd9"

    up = client.post(
        "/api/device/face-preview",
        content=jpeg_bytes,
        headers={**device_headers, "Content-Type": "image/jpeg"},
    )
    assert up.status_code == 200

    with client._client.websocket_connect(f"/api/face-preview/ws?token={token}") as ws:
        msg = ws.receive_json()
        assert msg["frame"]
        assert msg["updated_at"]


def test_device_config_sync_ack_and_push_dispatch(client, device_headers, monkeypatch):
    from app import push

    client.post("/api/contacts", json={"name": "Primary", "phone": "+639123456789"})
    client.post("/api/contacts", json={"name": "Backup", "phone": "09987654321"})
    client.put("/api/settings", json={"acknowledgment_seconds": 45, "device_sounds": False})

    cfg = client.get("/api/device/config", headers=device_headers)
    assert cfg.status_code == 200
    body = cfg.json()
    assert [c["phone"] for c in body["contacts"]] == ["+639123456789", "09987654321"]
    assert body["settings"]["acknowledgment_seconds"] == 45
    assert body["settings"]["device_sounds"] is False

    reg = client.post(
        "/api/push-tokens",
        json={"token": "ExponentPushToken[test-token-12345]", "platform": "android"},
    )
    assert reg.status_code == 201

    sent_batches = []
    monkeypatch.setattr(push, "_send_expo_messages", lambda msgs: sent_batches.append(msgs))

    ev = client.post(
        "/api/device/events",
        json={"type": "Intrusion", "title": "Intruder", "details": "Door opened"},
        headers=device_headers,
    )
    assert ev.status_code == 201
    event_id = ev.json()["id"]

    # Poll briefly because push dispatches on a daemon thread
    import time

    for _ in range(20):
        if sent_batches:
            break
        time.sleep(0.05)
    assert len(sent_batches) == 1
    assert sent_batches[0][0]["to"] == "ExponentPushToken[test-token-12345]"
    assert sent_batches[0][0]["data"]["event_id"] == event_id

    # App acknowledges ("I'm safe") and Pi sees it
    ack = client.post(f"/api/events/{event_id}/ack")
    assert ack.status_code == 200
    assert ack.json()["acknowledged_at"] is not None

    pi_ev = client.get(f"/api/device/events/{event_id}", headers=device_headers).json()
    assert pi_ev["acknowledged_at"] is not None

    # Delete push token on logout
    del_tok = client._client.request(
        "DELETE",
        "/api/push-tokens",
        headers=client._headers,
        json={"token": "ExponentPushToken[test-token-12345]", "platform": "android"},
    )
    assert del_tok.status_code == 204


def test_ownership_transfer_preserves_previous_owner_history(client, device_headers):
    # Owner A receives an intrusion event from their device
    ev_a = client.post(
        "/api/device/events",
        json={"type": "Intrusion", "title": "Owner A intrusion", "details": "Door"},
        headers=device_headers,
    )
    assert ev_a.status_code == 201

    # Owner A transfers the device
    tr = client.post(f"/api/devices/{device_headers['X-Device-Id']}/transfer")
    assert tr.status_code == 200
    assert tr.json()["transferred"] is True

    # Owner A still keeps their full historical event log
    hist_a = client.get("/api/events").json()
    assert len(hist_a) == 1
    assert hist_a[0]["title"] == "Owner A intrusion"

    # Buyer B registers a new account and pairs the reset Pi
    reg_b = client._client.post(
        "/api/auth/register",
        json={"full_name": "Buyer B", "phone": "09998887777", "password": "password123"},
    )
    assert reg_b.status_code == 201
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    pair_b = client._client.post(
        "/api/devices",
        headers=headers_b,
        json={"device_id": "newdeviceid456", "secret": "buyer-secret-456", "name": "Buyer Pi"},
    )
    assert pair_b.status_code == 201

    # Buyer B cannot see Owner A's private history
    assert client._client.get("/api/events", headers=headers_b).json() == []

    # New events on Buyer B's Pi go only to Buyer B
    ev_b = client._client.post(
        "/api/device/events",
        json={"type": "Intrusion", "title": "Buyer B intrusion", "details": "Door"},
        headers={"X-Device-Id": "newdeviceid456", "X-Device-Key": "buyer-secret-456"},
    )
    assert ev_b.status_code == 201
    assert [e["title"] for e in client._client.get("/api/events", headers=headers_b).json()] == [
        "Buyer B intrusion"
    ]
    assert [e["title"] for e in client.get("/api/events").json()] == [
        "Owner A intrusion"
    ]

import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

KEY = {"X-API-Key": "test-key"}


def test_backend_default_uses_database_folder(monkeypatch):
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    from app import config

    expected = Path(__file__).resolve().parents[2] / "database" / "contacts.db"
    assert Path(config.database_path()) == expected


def test_schema_creates_contacts_table_without_extra_contact_fields(tmp_path, monkeypatch):
    database_path = tmp_path / "contacts.db"
    monkeypatch.setenv("DATABASE_PATH", str(database_path))

    from app.database import init_db

    init_db()

    with closing(sqlite3.connect(database_path)) as db:
        columns = [
            row[1] for row in db.execute("PRAGMA table_info(contacts)").fetchall()
        ]
    assert columns == ["id", "full_name", "contact_number", "created_at", "updated_at"]


def test_existing_database_adds_event_title_column(tmp_path, monkeypatch):
    database_path = tmp_path / "existing.sqlite"
    monkeypatch.setenv("DATABASE_PATH", str(database_path))

    with closing(sqlite3.connect(database_path)) as db:
        db.executescript(
            """
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                phone_no TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                created_at TEXT
            );
            CREATE TABLE broadcasts_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                server_name TEXT,
                event_type TEXT NOT NULL,
                event_details TEXT,
                image_url TEXT,
                timestamp TEXT
            );
            """
        )

    from app.database import init_db

    init_db()

    with closing(sqlite3.connect(database_path)) as db:
        columns = {
            row[1] for row in db.execute("PRAGMA table_info(broadcasts_events)")
        }
    assert "title" in columns


def test_legacy_contacts_database_migrates_and_accepts_phone(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy.sqlite"
    monkeypatch.setenv("DATABASE_PATH", str(database_path))
    monkeypatch.setenv("DEVICE_API_KEY", "test-key")

    with closing(sqlite3.connect(database_path)) as db:
        db.execute(
            """CREATE TABLE emergency_contacts (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   name TEXT NOT NULL,
                   phone TEXT NOT NULL
               )"""
        )
        db.execute(
            "INSERT INTO emergency_contacts (name, phone) VALUES (?, ?)",
            ("Existing contact", "09123456789"),
        )
        db.commit()

    from app.main import app

    with TestClient(app) as legacy_client:
        existing = legacy_client.get("/api/contacts")
        assert existing.status_code == 200
        assert existing.json()[0]["phone"] == "09123456789"

        added = legacy_client.post(
            "/api/contacts",
            json={"name": "New contact", "phone": "+63 917 123 4567"},
        )
        assert added.status_code == 201
        assert added.json()["phone"] == "+63 917 123 4567"

    with closing(sqlite3.connect(database_path)) as db:
        stored_phone = db.execute(
            "SELECT contact_number FROM contacts WHERE full_name = ?",
            ("New contact",),
        ).fetchone()[0]
        legacy_columns = {
            row[1] for row in db.execute("PRAGMA table_info(emergency_contacts)")
        }
    assert stored_phone == "+63 917 123 4567"
    assert {"id", "name", "phone"}.issubset(legacy_columns)


@pytest.fixture()
def client(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("DATABASE_PATH", tmp.name)
    monkeypatch.setenv("DEVICE_API_KEY", "test-key")
    from app.main import app

    with TestClient(app) as c:
        yield c
    os.unlink(tmp.name)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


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


def test_mode_and_device_flow(client):
    assert client.get("/api/mode").json() == {"mode": None}
    assert client.get("/api/device/status").json()["status"] == "Unknown"
    assert client.put("/api/mode", json={"mode": "Away"}).json() == {"mode": "Away"}

    # Device endpoints require the API key
    assert client.post("/api/device/heartbeat", json={}).status_code == 401
    assert client.post("/api/device/heartbeat", json={}, headers={"X-API-Key": "bad"}).status_code == 401

    hb = client.post("/api/device/heartbeat", json={"firmware": "1.0.2"}, headers=KEY)
    assert hb.status_code == 200 and hb.json() == {"mode": "Away"}
    status = client.get("/api/device/status").json()
    assert status["status"] == "Online" and status["firmware"] == "1.0.2"

    ev = client.post(
        "/api/device/events",
        json={"type": "Intrusion", "title": "Door opened", "details": "front door"},
        headers=KEY,
    )
    assert ev.status_code == 201
    assert client.get("/api/events").json()[0]["title"] == "Door opened"


def test_device_goes_offline(client, monkeypatch):
    client.post("/api/device/heartbeat", json={}, headers=KEY)
    monkeypatch.setenv("DEVICE_OFFLINE_AFTER_SECONDS", "-1")
    assert client.get("/api/device/status").json()["status"] == "Offline"

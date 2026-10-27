import os
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

KEY = {"X-API-Key": "test-key"}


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


def test_event_rejects_bad_type(client):
    r = client.post("/api/events", json={"type": "Nope", "title": "x"})
    assert r.status_code == 422


def test_contacts_crud_validation_and_limit(client):
    assert client.post("/api/contacts", json={"name": "A", "phone": "123"}).status_code == 422
    r = client.post("/api/contacts", json={"name": " Mom ", "phone": "+63 912 345 6789"})
    assert r.status_code == 201 and r.json()["name"] == "Mom"
    cid = r.json()["id"]
    r = client.put(f"/api/contacts/{cid}", json={"name": "Mama", "phone": "09123456789"})
    assert r.json()["name"] == "Mama"
    for i in range(4):
        assert client.post("/api/contacts", json={"name": f"C{i}", "phone": "09123456789"}).status_code == 201
    assert client.post("/api/contacts", json={"name": "Extra", "phone": "09123456789"}).status_code == 409
    assert client.delete(f"/api/contacts/{cid}").status_code == 204
    assert client.put("/api/contacts/9999", json={"name": "X", "phone": "09123456789"}).status_code == 404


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

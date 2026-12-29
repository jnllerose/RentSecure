import json
import sys
from pathlib import Path

import pytest

FIRMWARE_DIR = Path(__file__).resolve().parents[2] / "device-firmware"
sys.path.insert(0, str(FIRMWARE_DIR))


def test_ble_chunk_round_trip():
    from ble_protocol import ChunkAssembler, encode_chunks

    payload = json.dumps({"ssids": [f"WiFi_{i}" for i in range(40)]}).encode("utf-8")
    chunks = encode_chunks(payload, max_payload=64)
    assert len(chunks) > 3

    asm = ChunkAssembler()
    out = None
    for ch in chunks:
        out = asm.feed(ch)
    assert out == payload


def test_ble_pairing_auth_and_factory_reset(tmp_path, monkeypatch):
    import ble_protocol
    import device_identity
    import reset
    import wifi

    ident_path = tmp_path / ".device_identity.json"
    monkeypatch.setattr(device_identity, "IDENTITY_PATH", ident_path)
    monkeypatch.setattr(reset, "HERE", tmp_path)
    monkeypatch.setattr(reset, "TO_WIPE", [ident_path, tmp_path / ".synced_config.json"])
    monkeypatch.setattr(reset, "FACE_MODEL", [])
    monkeypatch.setattr(wifi, "current_ssid", lambda: "HomeWiFi")
    monkeypatch.setattr(wifi, "get_lan_ip", lambda iface="wlan0": "192.168.1.50")
    monkeypatch.setattr(wifi, "forget_saved_wifi", lambda: ["HomeWiFi"])

    class DummyFirmware:
        class _S:
            value = "home"

        state = _S()
        door_open = False
        thermal_addr = 0x68
        buzzer = None
        face = "loaded"

        import threading
        _face_lock = threading.Lock()

        def arm(self):
            self.state.value = "away"

        def disarm(self):
            self.state.value = "home"

    fw = DummyFirmware()
    handler = ble_protocol.BleCommandHandler(firmware=fw)

    # 1. Unpaired device exposes pair info and allows claim
    pair = handler.get_pair_info()
    assert "device_id" in pair and "secret" in pair
    old_id = pair["device_id"]
    old_secret = pair["secret"]

    res = handler.handle_packet(
        json.dumps({"id": "1", "cmd": "claim", "secret": old_secret}).encode()
    )
    assert res["ok"] is True
    assert res["data"]["paired"] is True

    # 2. Paired device hides secret in get_pair_info
    locked = handler.get_pair_info()
    assert locked["error"] == "already_paired"

    # 3. Unauthenticated set_mode is rejected once paired
    unauth = handler.handle_packet(
        json.dumps({"id": "2", "cmd": "set_mode", "mode": "Away"}).encode()
    )
    assert unauth["ok"] is False
    assert unauth["error"] == "unauthorized"

    # 4. Authenticated HMAC command succeeds
    ch = handler.handle_packet(json.dumps({"id": "3", "cmd": "get_challenge"}).encode())
    nonce = ch["data"]["nonce"]
    auth_sig = ble_protocol.sign_command(old_secret, nonce, "set_mode")
    ok_mode = handler.handle_packet(
        json.dumps({"id": "4", "cmd": "set_mode", "mode": "Away", "auth": auth_sig}).encode()
    )
    assert ok_mode["ok"] is True
    assert ok_mode["data"]["mode"] == "Away"

    # 5. Factory reset wipes & provisions fresh unpaired identity
    ch2 = handler.handle_packet(json.dumps({"id": "5", "cmd": "get_challenge"}).encode())
    auth_reset = ble_protocol.sign_command(old_secret, ch2["data"]["nonce"], "factory_reset")
    reset_res = handler.handle_packet(
        json.dumps({"id": "6", "cmd": "factory_reset", "auth": auth_reset}).encode()
    )
    assert reset_res["ok"] is True
    assert reset_res["data"]["paired"] is False
    assert reset_res["data"]["device_id"] != old_id
    assert fw.face is None


def test_local_lan_server_requires_ble_session_token(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import local_server

    srv = local_server.LocalLanServer()
    client = TestClient(srv.app)

    # Without BLE-issued token, LAN endpoints reject unauthorized boarding-house peers
    assert client.get("/api/status").status_code == 401
    assert client.post("/api/face/start").status_code == 401

    tok = srv.issue_lan_token(ttl_sec=60.0)
    ok = client.get("/api/status", headers={"X-Lan-Token": tok})
    assert ok.status_code == 200
    assert "registered_faces" in ok.json()

    srv.revoke_lan_token()
    assert client.get("/api/status", headers={"X-Lan-Token": tok}).status_code == 401

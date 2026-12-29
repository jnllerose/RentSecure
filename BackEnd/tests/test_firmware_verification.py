"""Tests for instant DOOR_WATCH, consensus voting, intruder archetypes, and mode sync."""

import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIRMWARE_DIR = Path(__file__).resolve().parents[2] / "device-firmware"
for p in (str(BACKEND_DIR), str(FIRMWARE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)


def _cold_pixels() -> list[float]:
    return [24.0] * 64


def _hot_pixels() -> list[float]:
    px = [24.0] * 64
    for i in (27, 28, 35, 36):
        px[i] = 31.5
    return px


class _FakeReed:
    def __init__(self, is_open: bool = False):
        # Normally-open reed: is_pressed == True means door CLOSED
        self.is_pressed = not is_open

    def set_open(self, is_open: bool) -> None:
        self.is_pressed = not is_open


class _FakeCamera:
    def __init__(self, frames: list[object]):
        self._frames = frames
        self._idx = 0
        self.closed = False

    def capture_array(self):
        frame = self._frames[min(self._idx, len(self._frames) - 1)]
        self._idx += 1
        return frame

    def stop(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _SeqDetector:
    """Returns scripted YOLO detections [(x1, y1, x2, y2, conf, cls), ...] per call."""

    def __init__(self, script: list[list[tuple]]):
        self._script = script
        self._idx = 0

    def detect(self, _frame):
        dets = self._script[min(self._idx, len(self._script) - 1)]
        self._idx += 1
        return dets


class _SeqFaceRecognizer:
    """Returns scripted recognize_person_faces outputs per call."""

    def __init__(self, script: list[list[dict]], threshold: float = 60.0):
        self._script = script
        self._idx = 0
        self.threshold = threshold

    def recognize_person_faces(self, _frame, _person_boxes):
        res = self._script[min(self._idx, len(self._script) - 1)]
        self._idx += 1
        return res


def _make_fw(
    *,
    reed: _FakeReed,
    thermal_script: list[list[float]],
    person_script: list[list[tuple]] | None = None,
    face_script: list[list[dict]] | None = None,
    post_close_watch: float = 0.15,
    false_alarm_cooldown: float = 0.08,
):
    from firmware import Firmware, State

    fw = Firmware(
        exit_delay=0.0,
        entry_delay=0.0,
        verify_window=2.0,
        alarm_duration=5.0,
        post_close_watch=post_close_watch,
        false_alarm_cooldown=false_alarm_cooldown,
        thermal_poll_interval=0.01,
        verify_frame_interval=0.005,
        init_hardware=False,
    )
    fw.reed = reed
    fw.thermal_bus = object()
    fw.thermal_addr = 0x69
    fw.person = _SeqDetector(person_script or [[]])
    fw.face = _SeqFaceRecognizer(face_script) if face_script is not None else None
    fw.state = State.AWAY

    thermal_idx = {"i": 0}
    cam_opens = {"count": 0}
    alarms: list[dict] = []
    events: list[tuple[str, str]] = []
    mode_changes: list[str] = []

    def read_thermal():
        idx = thermal_idx["i"]
        thermal_idx["i"] += 1
        return thermal_script[min(idx, len(thermal_script) - 1)]

    def open_cam():
        cam_opens["count"] += 1
        return _FakeCamera([{"frame": i} for i in range(20)])

    fw._read_thermal_pixels = read_thermal
    fw._open_camera = open_cam
    fw._on_alarm = lambda payload: alarms.append(payload)
    fw._on_event = lambda et, details: events.append((et, str(details)))
    fw._on_mode_change = lambda mode: mode_changes.append(mode)
    return fw, cam_opens, alarms, events, mode_changes


def _wait_until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


# ---------------------------------------------------------------------------
# Pure consensus voting unit tests
# ---------------------------------------------------------------------------
def test_consensus_blocks_lucky_borderline_intruder_frames():
    from firmware import evaluate_verification_votes

    dec, name, _ = evaluate_verification_votes(
        frames_checked=10,
        person_hits=8,
        max_person_conf=0.72,
        owner_votes={"Edimar": 2},
        owner_dists={"Edimar": [58.5, 59.1]},
        unknown_votes=5,
        threshold=60.0,
        has_camera=True,
        early=False,
    )
    assert dec == "intruder"
    assert name is None


def test_consensus_clears_owner_despite_one_bad_frame():
    from firmware import evaluate_verification_votes

    dec, name, _ = evaluate_verification_votes(
        frames_checked=6,
        person_hits=6,
        max_person_conf=0.80,
        owner_votes={"Edimar": 3},
        owner_dists={"Edimar": [44.0, 46.5, 48.0]},
        unknown_votes=1,
        threshold=60.0,
        has_camera=True,
        early=False,
    )
    assert dec == "owner"
    assert name == "Edimar"


def test_consensus_catches_sprint_intruder_single_high_conf_frame():
    from firmware import evaluate_verification_votes

    dec, _, _ = evaluate_verification_votes(
        frames_checked=15,
        person_hits=1,
        max_person_conf=0.71,
        owner_votes={},
        owner_dists={},
        unknown_votes=0,
        threshold=60.0,
        has_camera=True,
        early=False,
    )
    assert dec == "intruder"


def test_consensus_filters_single_low_conf_glitch():
    from firmware import evaluate_verification_votes

    dec, _, _ = evaluate_verification_votes(
        frames_checked=15,
        person_hits=1,
        max_person_conf=0.30,
        owner_votes={},
        owner_dists={},
        unknown_votes=0,
        threshold=60.0,
        has_camera=True,
        early=False,
    )
    assert dec == "no_person"


# ---------------------------------------------------------------------------
# End-to-end Firmware DOOR_WATCH & scenario tests
# ---------------------------------------------------------------------------
def test_instant_intruder_triggers_immediate_alarm():
    from firmware import State

    reed = _FakeReed(is_open=True)
    fw, cam_opens, alarms, _events, _modes = _make_fw(
        reed=reed,
        thermal_script=[_hot_pixels(), _hot_pixels()],
        person_script=[[(100, 50, 300, 450, 0.78, 0)]] * 15,
        face_script=[[{"box": (140, 80, 90, 90), "name": "unknown", "distance": 84.0, "match": False, "sharpness": 90.0}]] * 15,
    )
    try:
        t0 = time.monotonic()
        fw._on_door_open()
        assert _wait_until(lambda: len(alarms) == 1, timeout=2.0)
        assert time.monotonic() - t0 < 1.5  # instant verify, no 15 s blind delay
        assert fw.state == State.ALARM
        assert cam_opens["count"] == 1
        assert alarms[0]["type"] == "intrusion"
    finally:
        fw.stop()


def test_late_hesitant_intruder_caught_while_door_stays_open():
    from firmware import State

    reed = _FakeReed(is_open=True)
    thermal_script = [_cold_pixels()] * 15 + [_hot_pixels(), _hot_pixels()]
    fw, cam_opens, alarms, _events, _modes = _make_fw(
        reed=reed,
        thermal_script=thermal_script,
        person_script=[[(100, 50, 300, 450, 0.81, 0)]] * 15,
        face_script=[[{"box": (140, 80, 90, 90), "name": "unknown", "distance": 79.0, "match": False, "sharpness": 85.0}]] * 15,
    )
    try:
        fw._on_door_open()
        assert _wait_until(lambda: len(alarms) == 1, timeout=2.5)
        assert fw.state == State.ALARM
        assert cam_opens["count"] == 1
    finally:
        fw.stop()


def test_quick_slip_intruder_caught_after_door_immediately_closes():
    from firmware import State

    reed = _FakeReed(is_open=False)
    thermal_script = [_cold_pixels()] * 5 + [_hot_pixels(), _hot_pixels()]
    fw, cam_opens, alarms, _events, _modes = _make_fw(
        reed=reed,
        thermal_script=thermal_script,
        person_script=[[(100, 50, 300, 450, 0.82, 0)]] * 15,
        face_script=[[]] * 15,  # masked / face hidden -> fail-secure ALARM
        post_close_watch=0.5,
    )
    try:
        fw._on_door_open()
        assert _wait_until(lambda: len(alarms) == 1, timeout=2.5)
        assert fw.state == State.ALARM
        assert cam_opens["count"] == 1
    finally:
        fw.stop()


def test_no_heat_keeps_camera_off_and_returns_to_away():
    from firmware import State

    reed = _FakeReed(is_open=False)
    fw, cam_opens, alarms, events, _modes = _make_fw(
        reed=reed,
        thermal_script=[_cold_pixels()] * 50,
        post_close_watch=0.1,
    )
    try:
        fw._on_door_open()
        assert _wait_until(lambda: fw.state == State.AWAY and len(events) >= 1, timeout=2.0)
        assert cam_opens["count"] == 0
        assert alarms == []
        assert events[0][0] == "non_intrusion"
    finally:
        fw.stop()


def test_false_alarm_heat_filtered_then_later_real_intruder_still_caught():
    from firmware import State

    reed = _FakeReed(is_open=True)
    thermal_script = [_hot_pixels(), _hot_pixels(), _hot_pixels(), _hot_pixels()]
    person_script = [[]] * 15 + [[(100, 50, 300, 450, 0.77, 0)]] * 15
    face_script = [[{"box": (140, 80, 90, 90), "name": "unknown", "distance": 91.0, "match": False, "sharpness": 75.0}]] * 15
    fw, cam_opens, alarms, events, _modes = _make_fw(
        reed=reed,
        thermal_script=thermal_script,
        person_script=person_script,
        face_script=face_script,
        false_alarm_cooldown=0.05,
    )
    try:
        fw._on_door_open()
        assert _wait_until(lambda: len(alarms) == 1, timeout=3.0)
        assert cam_opens["count"] == 2
        assert any(et == "non_intrusion" for et, _ in events)
        assert fw.state == State.ALARM
    finally:
        fw.stop()


def test_owner_verified_with_blur_skipped_auto_disarms_to_home():
    from firmware import State

    reed = _FakeReed(is_open=True)
    face_script = [
        [{"box": (140, 80, 90, 90), "name": "unknown", "distance": 82.0, "match": False, "sharpness": 12.0}],
        [{"box": (140, 80, 90, 90), "name": "Edimar", "distance": 43.0, "match": True, "sharpness": 95.0}],
        [{"box": (140, 80, 90, 90), "name": "Edimar", "distance": 45.0, "match": True, "sharpness": 92.0}],
        [{"box": (140, 80, 90, 90), "name": "Edimar", "distance": 44.0, "match": True, "sharpness": 98.0}],
    ]
    fw, cam_opens, alarms, events, mode_changes = _make_fw(
        reed=reed,
        thermal_script=[_hot_pixels(), _hot_pixels()],
        person_script=[[(100, 50, 300, 450, 0.85, 0)]] * 15,
        face_script=face_script,
    )
    try:
        fw._on_door_open()
        assert _wait_until(lambda: fw.state == State.HOME and len(mode_changes) == 1, timeout=2.0)
        assert alarms == []
        assert cam_opens["count"] == 1
        assert mode_changes == ["Home"]
        assert any(et == "owner" and "Edimar" in details for et, details in events)
    finally:
        fw.stop()


# ---------------------------------------------------------------------------
# Backend /api/device/mode & CloudSync anti-clobber tests
# ---------------------------------------------------------------------------
def test_device_mode_endpoint_syncs_owner_auto_disarm(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "mode_sync.db"))
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-0123456789-0123456789-0123456789")
    monkeypatch.delenv("S3_BUCKET", raising=False)

    from app.database import reset_db
    from app.limiter import limiter
    from app.main import app

    reset_db()
    limiter.reset()

    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"full_name": "Edimar", "phone": "09171234567", "password": "password123"},
        )
        assert reg.status_code == 201, reg.text
        u_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        dev_id = "rs_test_device_01"
        dev_secret = "super_secret_device_key_1234"
        bind = client.post(
            "/api/devices",
            headers=u_hdr,
            json={"device_id": dev_id, "secret": dev_secret, "name": "Room 101"},
        )
        assert bind.status_code == 201, bind.text
        d_hdr = {"X-Device-Id": dev_id, "X-Device-Key": dev_secret}

        # App sets Away mode -> heartbeat returns Away
        assert client.put("/api/mode", headers=u_hdr, json={"mode": "Away"}).status_code == 200
        hb1 = client.post("/api/device/heartbeat", headers=d_hdr, json={"firmware": "1.0.0"})
        assert hb1.status_code == 200 and hb1.json()["mode"] == "Away"

        # Pi pushes Home after owner face verification
        push = client.post("/api/device/mode", headers=d_hdr, json={"mode": "Home"})
        assert push.status_code == 200
        assert push.json()["mode"] == "Home"

        # Heartbeat and app /api/mode both reflect Home (never re-arms!)
        hb2 = client.post("/api/device/heartbeat", headers=d_hdr, json={"firmware": "1.0.0"})
        assert hb2.status_code == 200 and hb2.json()["mode"] == "Home"
        app_mode = client.get("/api/mode", headers=u_hdr)
        assert app_mode.status_code == 200 and app_mode.json()["mode"] == "Home"


def test_cloud_sync_flushes_pending_local_mode_before_applying_heartbeat(tmp_path, monkeypatch):
    import cloud
    import device_identity

    ident_path = tmp_path / ".device_identity.json"
    monkeypatch.setattr(device_identity, "IDENTITY_PATH", ident_path)
    monkeypatch.setattr(cloud, "CONFIG_CACHE_PATH", tmp_path / ".synced_config.json")
    device_identity.provision()

    cs = cloud.CloudSync(base_url="http://localhost:8000")
    pushed = []

    class _StubClient:
        def __init__(self):
            self.online = False

        def set_device_mode(self, mode):
            if not self.online:
                return False, "offline"
            pushed.append(mode)
            return True, json.dumps({"mode": mode})

    cs.client = _StubClient()
    cs._pending_mode = "Home"

    # While offline, flush returns False and keeps _pending_mode intact
    assert cs._flush_pending_mode() is False
    assert cs._pending_mode == "Home"

    # When connectivity returns, pending "Home" flushes and clears cleanly
    cs.client.online = True
    assert cs._flush_pending_mode() is True
    assert cs._pending_mode is None
    assert pushed == ["Home"]


def test_voice_sos_in_home_mode_returns_to_home_not_away():
    from firmware import Firmware, State

    fw = Firmware(alarm_duration=0.05, init_hardware=False)
    fw.reed = _FakeReed(is_open=True)
    fw.state = State.HOME
    try:
        fw._trigger_alarm(source="voice_sos", details="Heard wake phrase: help me")
        assert fw.state == State.ALARM
        assert _wait_until(lambda: fw.state == State.HOME, timeout=1.5)
    finally:
        fw.stop()


def test_whisper_repetition_hallucination_detector():
    from voice_trigger import WhisperTrigger

    assert WhisperTrigger._is_repetition_hallucination(
        "let me know please help me help me help me help me"
    )
    assert WhisperTrigger._is_repetition_hallucination(
        "whatever help help help help"
    )
    assert not WhisperTrigger._is_repetition_hallucination("please help me")
    assert not WhisperTrigger._is_repetition_hallucination("call police right now")


def test_vosk_match_result_requires_confidence_and_exact_phrase():
    from voice_trigger import VoskTrigger

    phrases = ["help me", "please help", "call police", "emergency help", "intruder alert"]

    # Low-confidence muffled movie speech is rejected
    muffled = {
        "result": [
            {"word": "help", "conf": 0.90},
            {"word": "me", "conf": 0.52},
        ],
        "text": "help me",
    }
    hit, _ = VoskTrigger.match_result(muffled, phrases, min_conf=0.78)
    assert hit is None

    # Clear high-confidence distress phrase matches
    clear = {
        "result": [
            {"word": "someone", "conf": 0.85},
            {"word": "please", "conf": 0.91},
            {"word": "help", "conf": 0.95},
        ],
        "text": "someone please help",
    }
    hit2, conf2 = VoskTrigger.match_result(clear, phrases, min_conf=0.78)
    assert hit2 == "please help"
    assert conf2 >= 0.90


def test_before_camera_open_preempts_preview_before_intrusion_verify():
    from firmware import State

    order = []
    reed = _FakeReed(is_open=True)
    fw, _cam_opens, alarms, _events, _modes = _make_fw(
        reed=reed,
        thermal_script=[_hot_pixels(), _hot_pixels()],
        person_script=[[(100, 50, 300, 450, 0.82, 0)]] * 15,
        face_script=[[{"box": (140, 80, 90, 90), "name": "unknown", "distance": 86.0, "match": False, "sharpness": 90.0}]] * 15,
    )
    orig_open = fw._open_camera

    def tracked_open():
        order.append("open_cam")
        return orig_open()

    fw._before_camera_open = lambda: order.append("stop_preview")
    fw._open_camera = tracked_open
    try:
        fw._on_door_open()
        assert _wait_until(lambda: len(alarms) == 1, timeout=2.0)
        assert order[:2] == ["stop_preview", "open_cam"]
        assert fw.state == State.ALARM
    finally:
        fw.stop()


def test_people_count_tracks_multiple_entrants_and_ignores_single_frame_glitch():
    from firmware import compute_people_count

    assert compute_people_count([]) == 0
    assert compute_people_count([1, 1, 1]) == 1
    # 1-frame double-box glitch stays 1
    assert compute_people_count([1, 2, 1, 1]) == 1
    # 2 people seen across >=2 frames -> 2
    assert compute_people_count([1, 2, 2, 2, 1]) == 2
    # 3 people seen across >=2 frames -> 3
    assert compute_people_count([2, 3, 3, 2]) == 3


def test_owner_verified_with_real_ov5647_sharpness_and_clahe_distance():
    from firmware import State

    reed = _FakeReed(is_open=True)
    # Real OV5647 measurements: sharpness ~21.8, CLAHE LBPH dist ~61.1 against threshold 70
    face_script = [
        [{"box": (232, 105, 176, 176), "name": "Edimar", "distance": 61.1, "match": True, "sharpness": 21.8}],
        [{"box": (232, 105, 176, 176), "name": "Edimar", "distance": 60.4, "match": True, "sharpness": 20.5}],
        [{"box": (232, 105, 176, 176), "name": "Edimar", "distance": 62.0, "match": True, "sharpness": 22.1}],
    ]
    fw, _cam_opens, alarms, events, mode_changes = _make_fw(
        reed=reed,
        thermal_script=[_hot_pixels(), _hot_pixels()],
        person_script=[[(118, 22, 469, 476, 0.92, 0)]] * 15,
        face_script=face_script,
    )
    fw.face.threshold = 70.0
    try:
        fw._on_door_open()
        assert _wait_until(lambda: fw.state == State.HOME and mode_changes == ["Home"], timeout=2.0)
        assert alarms == []
        assert any(et == "owner" and "Edimar" in details and "1 person" in details for et, details in events)
    finally:
        fw.stop()


def test_voice_sos_respects_app_setting_disabled():
    from firmware import Firmware, State

    class _StubVoice:
        def __init__(self):
            self.paused = False

        def pause(self):
            self.paused = True

        def resume(self):
            self.paused = False

        def run(self, on_trigger=None):
            on_trigger("help me")

    fw = Firmware(init_hardware=False)
    fw.voice = _StubVoice()
    fw.state = State.HOME
    alarms = []
    fw._on_alarm = lambda p: alarms.append(p)

    fw.set_voice_sos_enabled(False)
    assert fw.voice.paused is True
    fw._voice_loop()
    assert alarms == []
    assert fw.state == State.HOME


def test_firmware_silence_alarm_stops_alarm_and_restores_prior_mode():
    from firmware import Firmware, State

    fw = Firmware(alarm_duration=30.0, init_hardware=False)
    fw.state = State.AWAY
    try:
        fw._trigger_alarm(source="intrusion", details="test")
        assert fw.alarm_active is True
        assert fw.silence_alarm() is True
        assert fw.alarm_active is False
        assert fw.state == State.AWAY
    finally:
        fw.stop()


def test_media_prune_old_keeps_recent_and_protected(tmp_path):
    from media import MediaCapture

    mc = MediaCapture(snapshot_dir=tmp_path)
    created = []
    for i in range(6):
        p = tmp_path / f"clip_{i}.mp4"
        p.write_bytes(b"data")
        created.append(p)
        time.sleep(0.01)

    # Protect the oldest file (simulating offline_queue.db reference), keep 2 newest
    removed = mc.prune_old(keep=2, protected_paths=[str(created[0])])
    assert removed == 3
    assert created[0].exists()
    assert created[4].exists() and created[5].exists()
    assert not created[1].exists()


def test_silence_endpoint_and_user_scoped_contacts(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "silence_contacts.db"))
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-0123456789-0123456789-0123456789")
    monkeypatch.delenv("S3_BUCKET", raising=False)

    from app.database import reset_db
    from app.limiter import limiter
    from app.main import app

    reset_db()
    limiter.reset()

    with TestClient(app) as client:
        r1 = client.post(
            "/api/auth/register",
            json={"full_name": "Owner A", "phone": "09170000001", "password": "password123"},
        )
        r2 = client.post(
            "/api/auth/register",
            json={"full_name": "Buyer B", "phone": "09170000002", "password": "password123"},
        )
        hdr_a = {"Authorization": f"Bearer {r1.json()['access_token']}"}
        hdr_b = {"Authorization": f"Bearer {r2.json()['access_token']}"}

        # Owner A binds device & adds a private emergency contact
        dev_id, dev_sec = "rs_silence_dev_01", "secret_key_for_silence_test"
        assert client.post(
            "/api/devices",
            headers=hdr_a,
            json={"device_id": dev_id, "secret": dev_sec, "name": "Room A"},
        ).status_code == 201
        d_hdr = {"X-Device-Id": dev_id, "X-Device-Key": dev_sec}

        assert client.post(
            "/api/contacts",
            headers=hdr_a,
            json={"name": "Mom", "phone": "09171112222"},
        ).status_code == 201

        # Buyer B cannot see Owner A's contacts
        assert client.get("/api/contacts", headers=hdr_b).json() == []
        # Pi config sync receives Owner A's contact
        cfg = client.get("/api/device/config", headers=d_hdr).json()
        assert len(cfg["contacts"]) == 1 and cfg["contacts"][0]["name"] == "Mom"

        # Pi reports alarm_active=True -> Home status reflects alarm_active=True
        hb_on = client.post(
            "/api/device/heartbeat",
            headers=d_hdr,
            json={"firmware": "1.0.0", "alarm_active": True},
        )
        assert hb_on.status_code == 200 and hb_on.json()["silence_alarm"] is False
        st = client.get("/api/device/status", headers=hdr_a).json()
        assert st["alarm_active"] is True

        # Owner taps Silence Buzzer -> next Pi heartbeat receives silence_alarm=True
        sil = client.post("/api/device/silence", headers=hdr_a)
        assert sil.status_code == 200 and sil.json()["alarm_active"] is False
        hb_poll = client.post(
            "/api/device/heartbeat",
            headers=d_hdr,
            json={"firmware": "1.0.0", "alarm_active": True},
        )
        assert hb_poll.json()["silence_alarm"] is True

        # Pi confirms silenced=True -> silence flag clears
        hb_ack = client.post(
            "/api/device/heartbeat",
            headers=d_hdr,
            json={"firmware": "1.0.0", "alarm_active": False, "silenced": True},
        )
        assert hb_ack.json()["silence_alarm"] is False


def test_thermal_baseline_cancels_warm_enclosure_and_catches_close_person():
    """Live warm-enclosure empty grid stays cold; person filling half the FOV triggers via baseline."""
    from firmware import State

    # Real 8x8 empty-room frame captured from the Pi inside its enclosure (warm corners)
    empty_enclosure = [
        25.25, 25.25, 25.00, 26.00, 26.75, 26.50, 27.25, 28.25,
        25.00, 24.25, 24.75, 25.50, 26.75, 25.50, 26.00, 26.75,
        25.00, 23.00, 24.75, 24.75, 25.00, 24.75, 25.50, 25.75,
        25.75, 24.50, 24.75, 24.50, 25.00, 25.50, 25.25, 26.00,
        25.75, 25.50, 25.50, 24.75, 24.75, 25.00, 25.00, 25.25,
        26.25, 25.25, 25.75, 25.00, 25.00, 24.75, 25.25, 25.75,
        25.75, 25.75, 24.75, 26.00, 25.00, 25.50, 25.50, 26.75,
        25.50, 26.25, 26.00, 26.00, 25.75, 26.25, 26.50, 26.75,
    ]
    # Person fills half the 8x8 FOV (~27.0-28.75 C): drags median up to ~27.0 C
    # so spatial max-median is only 1.75 C, yet baseline delta is +2.0 to +3.5 C.
    occupied_room = list(empty_enclosure)
    for r in range(1, 6):
        for c in range(1, 7):
            occupied_room[r * 8 + c] = 27.25 if (r, c) not in ((2, 3), (2, 4), (3, 3), (3, 4)) else 28.50

    reed = _FakeReed(is_open=False)
    fw, _cam, _alarms, _events, _modes = _make_fw(
        reed=reed,
        thermal_script=[empty_enclosure, empty_enclosure, occupied_room],
    )
    try:
        # Spatial fallback on empty warm enclosure must NOT false-trigger
        is_hot_sp, _, _, _, sp_empty, _ = fw._sample_thermal(baseline=None)
        assert is_hot_sp is False
        assert sp_empty < 3

        # Learn empty-room AWAY baseline, then confirm empty stays cold
        fw._thermal_baseline = list(empty_enclosure)
        is_hot_bg_empty, _, _, _, _, bg_empty = fw._sample_thermal(baseline=fw._thermal_baseline)
        assert is_hot_bg_empty is False
        assert bg_empty == 0

        # Person enters -> baseline detects massive body-heat delta immediately
        is_hot_occ, _, _, _, _, bg_occ = fw._sample_thermal(baseline=fw._thermal_baseline)
        assert is_hot_occ is True
        assert bg_occ >= 10
    finally:
        fw.stop()


def test_thermal_confirm_window_catches_spaced_warm_room_hits():
    """Two hot hits 7 samples apart (~1.75 s) confirm inside the 12-sample (~3 s) window."""
    from firmware import State

    reed = _FakeReed(is_open=True)
    # 1 hot hit, 6 borderline cold frames, then 2nd hot hit (previously dropped by maxlen=6)
    thermal_script = [_hot_pixels()] + [_cold_pixels()] * 6 + [_hot_pixels()] * 5
    fw, cam_opens, alarms, _events, _modes = _make_fw(
        reed=reed,
        thermal_script=thermal_script,
        person_script=[[(100, 50, 300, 450, 0.80, 0)]] * 15,
        face_script=[[{"box": (140, 80, 90, 90), "name": "unknown", "distance": 75.0, "match": False, "sharpness": 80.0}]] * 15,
    )
    try:
        fw._on_door_open()
        assert _wait_until(lambda: len(alarms) == 1, timeout=2.5)
        assert fw.state == State.ALARM
        assert cam_opens["count"] == 1
    finally:
        fw.stop()






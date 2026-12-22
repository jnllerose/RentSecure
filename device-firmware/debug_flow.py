#!/usr/bin/env python3
"""
debug_flow.py — Live Logic-Flow Debugger for RentSecure (Pi 4B)
===============================================================

Visualizes the entire intrusion-detection pipeline in real time in a browser
(AND prints every step to the terminal) so you can verify:
  1. Reed switch (door OPEN / CLOSED)
  2. Thermal AMG8833 8x8 heatmap + ambient / max / hot-pixel trigger rule
  3. Live OV5647 camera feed with YOLO person boxes + LBPH face match/distance
  4. Full state machine (HOME -> EXIT_DELAY -> AWAY -> ENTRY_DELAY -> VERIFYING -> ALARM)

IMPORTANT: Stop the background service before running so GPIO/camera don't clash:
    sudo systemctl stop rentsecure
    ~/RentSecure/sensor-tests/venv/bin/python debug_flow.py --port 8085
    # When done:
    sudo systemctl start rentsecure
"""

import argparse
import collections
import json
import subprocess
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from config import BUZZER, CAMERA, LEDS, MODELS, REED, THERMAL

app = FastAPI(title="RentSecure Logic-Flow Debugger")

# Shared live debug state
_lock = threading.Lock()
_stop_event = threading.Event()
_trace = collections.deque(maxlen=120)

_state = {
    "fsm_state": "HOME",
    "door_open": False,
    "exit_delay": 3.0,
    "entry_delay": 3.0,
    "verify_window": 8.0,
    "alarm_active": False,
    "thermal": {
        "available": False,
        "addr": None,
        "pixels": [0.0] * 64,
        "ambient": 0.0,
        "max_c": 0.0,
        "hot_count": 0,
        "hot_min_pixels": THERMAL["hot_min_pixels"],
        "hot_delta_c": THERMAL["hot_delta_c"],
        "hot_min_c": THERMAL["hot_min_c"],
        "triggered": False,
        "streak": 0,
    },
    "vision": {
        "person_backend": None,
        "person_present": False,
        "person_count": 0,
        "person_confs": [],
        "face_loaded": False,
        "face_labels": {},
        "face_threshold": MODELS.get("face_threshold", 75.0),
        "faces": [],
        "fps": 0.0,
    },
    "verifying": {
        "active": False,
        "frames_checked": 0,
        "person_hits": 0,
        "owner_hits": 0,
        "unknown_hits": 0,
        "last_verdict": "Idle",
    },
}

_latest_jpeg = None
_latest_jpeg_lock = threading.Lock()

# Hardware handles
_reed = None
_buzzer = None
_leds = {}
_thermal_bus = None
_thermal_addr = None
_person_det = None
_face_rec = None


def log_trace(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with _lock:
        _trace.appendleft(line)


def _init_hardware() -> None:
    global _reed, _buzzer, _leds, _thermal_bus, _thermal_addr, _person_det, _face_rec

    try:
        from gpiozero import Button, LED

        _reed = Button(REED["gpio"], pull_up=True, bounce_time=0.05)
        _buzzer = LED(BUZZER["gpio"], active_high=BUZZER.get("active_high", False))
        _leds = {name: LED(pin) for name, pin in LEDS.items()}
        log_trace("GPIO initialized (reed=GPIO%d, buzzer=GPIO%d)" % (REED["gpio"], BUZZER["gpio"]))
    except Exception as e:
        log_trace("GPIO init warning: %s (is rentsecure.service still running?)" % e)

    try:
        from test_thermal import _get_bus, find_sensor

        _thermal_bus = _get_bus(THERMAL["i2c_bus"])
        _thermal_addr = find_sensor(_thermal_bus, THERMAL["addresses"])
        with _lock:
            _state["thermal"]["available"] = _thermal_addr is not None
            _state["thermal"]["addr"] = hex(_thermal_addr) if _thermal_addr else None
        log_trace(
            "Thermal AMG8833: %s" % (hex(_thermal_addr) if _thermal_addr else "NOT FOUND")
        )
    except Exception as e:
        log_trace("Thermal init error: %s" % e)

    try:
        from models import PersonDetector

        _person_det = PersonDetector(
            MODELS["person_detector"], conf=MODELS.get("person_conf", 0.40)
        )
        with _lock:
            _state["vision"]["person_backend"] = getattr(_person_det, "backend", "ncnn")
        log_trace("YOLO PersonDetector loaded (%s)" % _state["vision"]["person_backend"])
    except Exception as e:
        log_trace("PersonDetector init error: %s" % e)

    try:
        if Path(MODELS["face_recognizer"]).exists():
            from models import load_face_recognizer

            _face_rec = load_face_recognizer()
            with _lock:
                _state["vision"]["face_loaded"] = True
                _state["vision"]["face_labels"] = dict(_face_rec.labels)
                _state["vision"]["face_threshold"] = _face_rec.threshold
            log_trace(
                "FaceRecognizer loaded: labels=%s threshold=%.1f"
                % (_face_rec.labels, _face_rec.threshold)
            )
        else:
            log_trace("No face_recognizer.yml found (all faces will show as unregistered)")
    except Exception as e:
        log_trace("FaceRecognizer init error: %s" % e)


def _read_door_open() -> bool:
    if _reed is None:
        return False
    normally_open = REED.get("normally_open", True)
    return (not _reed.is_pressed) if normally_open else _reed.is_pressed


def _set_led(name: str, on: bool) -> None:
    led = _leds.get(name)
    if led is None:
        return
    try:
        led.on() if on else led.off()
    except Exception:
        pass


def _silence_buzzer() -> None:
    if _buzzer is not None:
        try:
            _buzzer.off()
        except Exception:
            pass
    _set_led("red", False)
    with _lock:
        _state["alarm_active"] = False


def _sound_alarm(duration: float = 8.0) -> None:
    with _lock:
        _state["alarm_active"] = True
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline and not _stop_event.is_set():
        with _lock:
            if _state["fsm_state"] != "ALARM":
                break
        if _buzzer is not None:
            try:
                _buzzer.on()
            except Exception:
                pass
        led = _leds.get("red")
        if led is not None:
            try:
                led.toggle()
            except Exception:
                pass
        time.sleep(0.25)
    _silence_buzzer()
    with _lock:
        if _state["fsm_state"] == "ALARM":
            _state["fsm_state"] = "AWAY"
            _set_led("green", True)


def _thermal_loop() -> None:
    from test_thermal import read_pixels

    streak = 0
    while not _stop_event.is_set():
        if _thermal_bus is not None and _thermal_addr is not None:
            try:
                pixels = read_pixels(_thermal_bus, _thermal_addr)
                ambient = float(np.median(pixels))
                max_c = float(max(pixels))
                hot = sum(
                    1
                    for t in pixels
                    if t >= ambient + THERMAL["hot_delta_c"] and t > THERMAL["hot_min_c"]
                )
                hit = hot >= THERMAL["hot_min_pixels"]
                streak = streak + 1 if hit else 0
                with _lock:
                    _state["thermal"].update(
                        {
                            "pixels": [round(float(x), 1) for x in pixels],
                            "ambient": round(ambient, 1),
                            "max_c": round(max_c, 1),
                            "hot_count": hot,
                            "triggered": streak >= 2,
                            "streak": streak,
                        }
                    )
            except Exception as e:
                log_trace("Thermal read error: %s" % e)
        time.sleep(0.4)


def _camera_loop() -> None:
    global _latest_jpeg
    try:
        from picamera2 import Picamera2

        picam2 = Picamera2()
        picam2.configure(
            picam2.create_preview_configuration(
                main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"},
                buffer_count=2,
            )
        )
        picam2.start()
        log_trace("OV5647 camera stream started (%dx%d)" % (CAMERA["width"], CAMERA["height"]))
    except Exception as e:
        log_trace("Camera start error: %s" % e)
        return

    try:
        while not _stop_event.is_set():
            t0 = time.monotonic()
            bgr = picam2.capture_array()
            annotated = bgr.copy()

            dets = _person_det.detect(bgr) if _person_det is not None else []
            for x1, y1, x2, y2, conf, _cls in dets:
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (40, 220, 110), 2)
                cv2.putText(
                    annotated,
                    "person %.2f" % conf,
                    (x1, max(18, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (40, 220, 110),
                    2,
                )

            face_results = []
            if _face_rec is not None:
                face_results = _face_rec.recognize_faces(bgr)
                for r in face_results:
                    x, y, w, h = r["box"]
                    color = (40, 220, 110) if r["match"] else (40, 70, 255)
                    tag = "%s (%.1f %s)" % (
                        r["name"],
                        r["distance"],
                        "MATCH" if r["match"] else "UNREG",
                    )
                    cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)
                    cv2.putText(
                        annotated,
                        tag,
                        (x, max(18, y - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        color,
                        2,
                    )
            else:
                from models import detect_faces

                for x, y, w, h in detect_faces(bgr):
                    cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 200, 255), 2)
                    cv2.putText(
                        annotated,
                        "face (no model)",
                        (x, max(18, y - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 200, 255),
                        2,
                    )

            with _lock:
                fsm = _state["fsm_state"]
                door = _state["door_open"]
                therm_hot = _state["thermal"]["hot_count"]
                therm_trig = _state["thermal"]["triggered"]

            dt = max(0.001, time.monotonic() - t0)
            fps = 1.0 / dt

            with _lock:
                _state["vision"].update(
                    {
                        "person_present": len(dets) > 0,
                        "person_count": len(dets),
                        "person_confs": [round(float(d[4]), 2) for d in dets],
                        "faces": face_results,
                        "fps": round(fps, 1),
                    }
                )

            hud = "%s | Door:%s | Heat:%s(%dpx) | %.1ffps" % (
                fsm,
                "OPEN" if door else "CLOSED",
                "HOT" if therm_trig else "CLR",
                therm_hot,
                fps,
            )
            cv2.rectangle(annotated, (0, 0), (annotated.shape[1], 28), (15, 20, 32), -1)
            cv2.putText(
                annotated, hud, (8, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (230, 240, 250), 1
            )

            ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 75])
            if ok:
                with _latest_jpeg_lock:
                    _latest_jpeg = bytes(buf)

            time.sleep(0.03)
    finally:
        picam2.stop()
        picam2.close()


def _run_verification_pipeline(reason: str = "door open") -> None:
    with _lock:
        _state["fsm_state"] = "VERIFYING"
        _state["verifying"] = {
            "active": True,
            "frames_checked": 0,
            "person_hits": 0,
            "owner_hits": 0,
            "unknown_hits": 0,
            "last_verdict": f"Verifying ({reason})…",
        }
    _set_led("yellow", False)
    log_trace("=== VERIFYING (%s) ===" % reason)

    # Step 1: Thermal gate
    with _lock:
        win = float(_state["verify_window"])
        therm_avail = _state["thermal"]["available"]
    thermal_ok = not therm_avail
    if therm_avail:
        deadline = time.monotonic() + win
        while time.monotonic() < deadline and not _stop_event.is_set():
            with _lock:
                if _state["fsm_state"] != "VERIFYING":
                    log_trace("Verification aborted (disarmed)")
                    _state["verifying"]["active"] = False
                    return
                t = dict(_state["thermal"])
            if t["triggered"]:
                thermal_ok = True
                log_trace(
                    "Step 1 THERMAL: TRIGGERED (ambient=%.1fC, max=%.1fC, hot=%d/%d)"
                    % (t["ambient"], t["max_c"], t["hot_count"], t["hot_min_pixels"])
                )
                break
            time.sleep(0.25)
    else:
        log_trace("Step 1 THERMAL: skipped (sensor not connected)")

    if not thermal_ok:
        with _lock:
            _state["fsm_state"] = "AWAY"
            _state["verifying"]["active"] = False
            _state["verifying"]["last_verdict"] = "Non-intrusion: no heat detected"
        _set_led("green", True)
        log_trace("VERDICT: NON-INTRUSION (no thermal heat within %.1fs)" % win)
        return

    # Step 2: Multi-frame YOLO + face verification
    frames_checked = 0
    person_hits = 0
    owner_hits = 0
    unknown_hits = 0
    best_owner_name = None
    best_owner_dist = 999.0
    deadline = time.monotonic() + 4.5

    while frames_checked < 15 and time.monotonic() < deadline and not _stop_event.is_set():
        with _lock:
            if _state["fsm_state"] != "VERIFYING":
                log_trace("Verification aborted (disarmed)")
                _state["verifying"]["active"] = False
                return
            vis = dict(_state["vision"])

        frames_checked += 1
        has_person = vis["person_present"]
        if has_person:
            person_hits += 1
            faces = vis["faces"]
            if faces:
                matched = [f for f in faces if f["match"]]
                if matched:
                    owner_hits += 1
                    best = min(matched, key=lambda f: f["distance"])
                    if best["distance"] < best_owner_dist:
                        best_owner_dist = best["distance"]
                        best_owner_name = best["name"]
                    log_trace(
                        "Step 2 Frame %d/15: person=YES face=%s dist=%.1f (OWNER MATCH %d/2)"
                        % (frames_checked, best["name"], best["distance"], owner_hits)
                    )
                else:
                    unknown_hits += 1
                    worst = faces[0]
                    log_trace(
                        "Step 2 Frame %d/15: person=YES face=%s dist=%.1f (UNREGISTERED)"
                        % (frames_checked, worst["name"], worst["distance"])
                    )
            else:
                log_trace("Step 2 Frame %d/15: person=YES face=NONE" % frames_checked)
        else:
            log_trace("Step 2 Frame %d/15: person=NO" % frames_checked)

        with _lock:
            _state["verifying"].update(
                {
                    "frames_checked": frames_checked,
                    "person_hits": person_hits,
                    "owner_hits": owner_hits,
                    "unknown_hits": unknown_hits,
                }
            )

        if owner_hits >= 2:
            with _lock:
                _state["fsm_state"] = "AWAY"
                _state["verifying"]["active"] = False
                _state["verifying"]["last_verdict"] = (
                    f"Owner cleared ({best_owner_name}, {owner_hits}/{frames_checked} frames)"
                )
            _set_led("green", True)
            log_trace(
                "VERDICT: OWNER VERIFIED (%s, %d/%d frames) -> NO ALARM"
                % (best_owner_name, owner_hits, frames_checked)
            )
            return

        time.sleep(0.28)

    if person_hits < 2:
        with _lock:
            _state["fsm_state"] = "AWAY"
            _state["verifying"]["active"] = False
            _state["verifying"]["last_verdict"] = (
                f"Non-intrusion: person not sustained ({person_hits}/{frames_checked})"
            )
        _set_led("green", True)
        log_trace(
            "VERDICT: NON-INTRUSION (person_hits=%d/%d)" % (person_hits, frames_checked)
        )
        return

    threshold = _state["vision"]["face_threshold"]
    if owner_hits == 1 and unknown_hits == 0 and best_owner_dist <= (threshold - 8.0):
        with _lock:
            _state["fsm_state"] = "AWAY"
            _state["verifying"]["active"] = False
            _state["verifying"]["last_verdict"] = (
                f"Owner cleared ({best_owner_name}, dist={best_owner_dist:.1f})"
            )
        _set_led("green", True)
        log_trace("VERDICT: OWNER VERIFIED (strong single frame) -> NO ALARM")
        return

    with _lock:
        _state["fsm_state"] = "ALARM"
        _state["verifying"]["active"] = False
        _state["verifying"]["last_verdict"] = (
            f"ALARM! Unregistered person ({person_hits} person, {unknown_hits} unreg, {owner_hits} owner)"
        )
    log_trace(
        "VERDICT: INTRUDER CONFIRMED (person_hits=%d, unknown=%d, owner=%d) -> ALARM (would record 8s clip)"
        % (person_hits, unknown_hits, owner_hits)
    )
    threading.Thread(target=_sound_alarm, args=(6.0,), daemon=True).start()


def _start_entry_delay(reason: str = "door open") -> None:
    with _lock:
        if _state["fsm_state"] != "AWAY":
            return
        _state["fsm_state"] = "ENTRY_DELAY"
        delay = float(_state["entry_delay"])
    log_trace("Door opened while ARMED -> ENTRY_DELAY (%.1fs)" % delay)

    def _wait():
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline and not _stop_event.is_set():
            with _lock:
                if _state["fsm_state"] != "ENTRY_DELAY":
                    return
            led = _leds.get("yellow")
            if led is not None:
                try:
                    led.toggle()
                except Exception:
                    pass
            time.sleep(0.2)
        with _lock:
            if _state["fsm_state"] != "ENTRY_DELAY":
                return
        _run_verification_pipeline(reason)

    threading.Thread(target=_wait, daemon=True).start()


def _door_loop() -> None:
    last_door = _read_door_open()
    pending_door = last_door
    pending_since = time.monotonic()
    with _lock:
        _state["door_open"] = last_door
    log_trace("Initial door state: %s" % ("OPEN" if last_door else "CLOSED"))

    while not _stop_event.is_set():
        door = _read_door_open()
        now = time.monotonic()
        if door != pending_door:
            pending_door = door
            pending_since = now
        elif door != last_door and (now - pending_since) >= 0.25:
            last_door = door
            with _lock:
                _state["door_open"] = door
                fsm = _state["fsm_state"]
            log_trace("REED: Door %s (fsm=%s)" % ("OPENED" if door else "CLOSED", fsm))
            if door and fsm == "AWAY":
                _start_entry_delay("reed opened")
        time.sleep(0.05)


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RentSecure — Logic-Flow Debugger</title>
<style>
  body { font-family: system-ui, sans-serif; background:#0d131a; color:#e6edf3; margin:0; padding:16px; }
  h1 { margin:0 0 12px; font-size:20px; color:#58a6ff; }
  .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap:14px; }
  .card { background:#161f29; border:1px solid #263241; border-radius:12px; padding:14px; }
  .card h2 { margin:0 0 10px; font-size:14px; text-transform:uppercase; letter-spacing:.06em; color:#8b9bb0; }
  img.feed { width:100%; border-radius:8px; background:#000; display:block; }
  .row { display:flex; justify-content:space-between; align-items:center; margin:6px 0; font-size:14px; }
  .badge { padding:3px 9px; border-radius:999px; font-weight:700; font-size:12px; background:#233040; }
  .ok { background:#164e36; color:#5ce09e; }
  .warn { background:#5c3d11; color:#ffd175; }
  .bad { background:#5e1d1d; color:#ff8a8a; }
  .btns { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
  button { border:0; border-radius:8px; padding:8px 12px; font-weight:700; cursor:pointer; background:#287252; color:#fff; }
  button.sec { background:#2a394a; }
  button.danger { background:#a33f3f; }
  .heatmap { display:grid; grid-template-columns:repeat(8, 1fr); gap:3px; margin-top:8px; }
  .cell { text-align:center; padding:6px 2px; border-radius:4px; font-size:11px; font-weight:700; color:#fff; }
  .trace { font-family: ui-monospace, monospace; font-size:12px; max-height:280px; overflow:auto; background:#0a0f15; padding:10px; border-radius:8px; border:1px solid #222d3a; }
  .trace div { padding:2px 0; border-bottom:1px solid #131b24; }
  input[type=number] { width:56px; background:#0a0f15; color:#fff; border:1px solid #2b3847; border-radius:6px; padding:4px 6px; }
</style>
</head>
<body>
  <h1>RentSecure — Live Logic-Flow Debugger</h1>
  <div class="grid">
    <div class="card">
      <h2>Camera + AI Overlay (YOLO + Face LBPH)</h2>
      <img class="feed" src="/video_feed" alt="Live feed">
      <div class="row"><span>Person Detector</span><span id="person" class="badge">—</span></div>
      <div class="row"><span>Faces Detected</span><span id="faces" class="badge">—</span></div>
      <div class="row"><span>Loaded Labels</span><span id="labels" style="font-size:12px;color:#9fb0c4">—</span></div>
    </div>

    <div class="card">
      <h2>State Machine &amp; Controls</h2>
      <div class="row"><span>FSM State</span><span id="fsm" class="badge">—</span></div>
      <div class="row"><span>Reed Door Sensor</span><span id="door" class="badge">—</span></div>
      <div class="row"><span>Verification Tally</span><span id="tally" style="font-size:12px;color:#9fb0c4">—</span></div>
      <div class="row"><span>Last Verdict</span><span id="verdict" style="font-size:12px;color:#ffd175">—</span></div>
      <div class="row">
        <span>Test Delays (exit / entry / verify s)</span>
        <span>
          <input id="exit_s" type="number" value="3" min="0" max="60">
          <input id="entry_s" type="number" value="3" min="0" max="60">
          <input id="verify_s" type="number" value="8" min="1" max="30">
        </span>
      </div>
      <div class="btns">
        <button onclick="act('/api/arm')">Arm (AWAY)</button>
        <button class="sec" onclick="act('/api/disarm')">Disarm (HOME)</button>
        <button class="sec" onclick="act('/api/sim-door')">Simulate Door Open</button>
        <button class="sec" onclick="act('/api/verify-now')">Verify Once Now</button>
        <button class="danger" onclick="act('/api/silence')">Silence Buzzer</button>
      </div>
    </div>

    <div class="card">
      <h2>Thermal AMG8833 (8x8)</h2>
      <div class="row"><span>Status</span><span id="therm-status" class="badge">—</span></div>
      <div class="row"><span>Ambient / Max / Hot px</span><span id="therm-stats" style="font-size:13px">—</span></div>
      <div id="heatmap" class="heatmap"></div>
    </div>

    <div class="card">
      <h2>Live Decision Trace</h2>
      <div id="trace" class="trace"></div>
    </div>
  </div>
<script>
  async function act(url) {
    const body = {
      exit_delay: Number(document.getElementById('exit_s').value || 3),
      entry_delay: Number(document.getElementById('entry_s').value || 3),
      verify_window: Number(document.getElementById('verify_s').value || 8),
    };
    await fetch(url, { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body) });
    refresh();
  }
  function heatColor(t, amb) {
    const d = t - amb;
    if (d >= 3.0 && t > 25) return '#b91c1c';
    if (d >= 2.0 && t > 25) return '#d97706';
    if (d >= 1.0) return '#0f766e';
    return '#1e293b';
  }
  async function refresh() {
    try {
      const s = await (await fetch('/api/state')).json();
      const fsm = document.getElementById('fsm');
      fsm.textContent = s.fsm_state;
      fsm.className = 'badge ' + (s.fsm_state === 'ALARM' ? 'bad' : s.fsm_state === 'AWAY' ? 'ok' : 'warn');

      const door = document.getElementById('door');
      door.textContent = s.door_open ? 'OPEN' : 'CLOSED';
      door.className = 'badge ' + (s.door_open ? 'bad' : 'ok');

      const person = document.getElementById('person');
      person.textContent = s.vision.person_present
        ? 'YES (' + s.vision.person_confs.join(', ') + ')'
        : 'NO (' + s.vision.fps + ' fps)';
      person.className = 'badge ' + (s.vision.person_present ? 'ok' : '');

      const faces = document.getElementById('faces');
      if (s.vision.faces.length) {
        faces.textContent = s.vision.faces.map(f => `${f.name}:${f.distance}`).join(' | ');
        faces.className = 'badge ' + (s.vision.faces.some(f => f.match) ? 'ok' : 'bad');
      } else {
        faces.textContent = 'none';
        faces.className = 'badge';
      }
      document.getElementById('labels').textContent =
        s.vision.face_loaded ? JSON.stringify(s.vision.face_labels) + ' (<= ' + s.vision.face_threshold + ')' : 'No model';

      document.getElementById('tally').textContent =
        `frames=${s.verifying.frames_checked} person=${s.verifying.person_hits} owner=${s.verifying.owner_hits} unreg=${s.verifying.unknown_hits}`;
      document.getElementById('verdict').textContent = s.verifying.last_verdict;

      const ts = document.getElementById('therm-status');
      ts.textContent = s.thermal.available
        ? (s.thermal.triggered ? 'TRIGGERED (streak ' + s.thermal.streak + ')' : 'CLEAR (streak ' + s.thermal.streak + ')')
        : 'NOT FOUND';
      ts.className = 'badge ' + (s.thermal.triggered ? 'bad' : 'ok');
      document.getElementById('therm-stats').textContent =
        `${s.thermal.ambient}°C / ${s.thermal.max_c}°C / ${s.thermal.hot_count}/${s.thermal.hot_min_pixels} px`;

      const hm = document.getElementById('heatmap');
      hm.innerHTML = '';
      for (const p of s.thermal.pixels) {
        const d = document.createElement('div');
        d.className = 'cell';
        d.style.background = heatColor(p, s.thermal.ambient);
        d.textContent = p.toFixed(0);
        hm.appendChild(d);
      }

      document.getElementById('trace').innerHTML =
        s.trace.map(line => `<div>${line}</div>`).join('');
    } catch {}
  }
  setInterval(refresh, 400);
  refresh();
</script>
</body>
</html>"""


class DelayCfg(BaseModel):
    exit_delay: float = 3.0
    entry_delay: float = 3.0
    verify_window: float = 8.0


def _apply_cfg(cfg: DelayCfg | None) -> None:
    if cfg is None:
        return
    with _lock:
        _state["exit_delay"] = max(0.0, cfg.exit_delay)
        _state["entry_delay"] = max(0.0, cfg.entry_delay)
        _state["verify_window"] = max(1.0, cfg.verify_window)


@app.get("/", response_class=HTMLResponse)
def index():
    return HTML


@app.get("/api/state")
def get_state():
    with _lock:
        return JSONResponse({**_state, "trace": list(_trace)})


@app.get("/video_feed")
def video_feed():
    def gen():
        while not _stop_event.is_set():
            with _latest_jpeg_lock:
                jpg = _latest_jpeg
            if jpg is not None:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
            time.sleep(0.1)

    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.post("/api/arm")
def api_arm(cfg: DelayCfg | None = None):
    _apply_cfg(cfg)
    with _lock:
        _state["fsm_state"] = "EXIT_DELAY"
        delay = float(_state["exit_delay"])
    log_trace("Arming -> EXIT_DELAY (%.1fs)" % delay)

    def _run():
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline and not _stop_event.is_set():
            with _lock:
                if _state["fsm_state"] != "EXIT_DELAY":
                    return
            time.sleep(0.1)
        with _lock:
            if _state["fsm_state"] != "EXIT_DELAY":
                return
            _state["fsm_state"] = "AWAY"
            door_now = _state["door_open"]
        _set_led("yellow", False)
        _set_led("green", True)
        log_trace("Armed (AWAY). Door is currently %s" % ("OPEN" if door_now else "CLOSED"))
        if door_now:
            _start_entry_delay("door open at arming")

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True}


@app.post("/api/disarm")
def api_disarm(cfg: DelayCfg | None = None):
    _apply_cfg(cfg)
    _silence_buzzer()
    with _lock:
        _state["fsm_state"] = "HOME"
    _set_led("green", False)
    _set_led("yellow", True)
    log_trace("Disarmed -> HOME")
    return {"ok": True}


@app.post("/api/sim-door")
def api_sim_door(cfg: DelayCfg | None = None):
    _apply_cfg(cfg)
    with _lock:
        fsm = _state["fsm_state"]
    if fsm != "AWAY":
        log_trace("Simulate door open ignored (FSM is %s, arm AWAY first)" % fsm)
        return {"ok": False, "fsm_state": fsm}
    _start_entry_delay("simulated door open")
    return {"ok": True}


@app.post("/api/verify-now")
def api_verify_now(cfg: DelayCfg | None = None):
    _apply_cfg(cfg)
    threading.Thread(
        target=_run_verification_pipeline, args=("manual trigger",), daemon=True
    ).start()
    return {"ok": True}


@app.post("/api/silence")
def api_silence():
    _silence_buzzer()
    log_trace("Buzzer silenced")
    return {"ok": True}


def _service_active() -> bool:
    try:
        r = subprocess.run(
            ["systemctl", "is-active", "--quiet", "rentsecure"],
            capture_output=True,
        )
        return r.returncode == 0
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser(description="RentSecure live logic-flow debugger")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8085)
    args = ap.parse_args()

    if _service_active():
        print(
            "[WARNING] rentsecure.service is currently active! Stop it first so it "
            "doesn't conflict with GPIO/camera:\n"
            "  sudo systemctl stop rentsecure\n"
        )

    _init_hardware()
    threading.Thread(target=_thermal_loop, daemon=True).start()
    threading.Thread(target=_camera_loop, daemon=True).start()
    threading.Thread(target=_door_loop, daemon=True).start()

    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    finally:
        _stop_event.set()
        _silence_buzzer()


if __name__ == "__main__":
    main()

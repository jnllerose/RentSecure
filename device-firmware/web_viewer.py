#!/usr/bin/env python3
"""
web_viewer.py — RentSecure sensor & AI dashboard (Raspberry Pi 4B 2GB tuned)
============================================================================

Serves a lightweight offline-first web dashboard for testing every sensor AND:
  * Face dataset capture + ZIP download (for train_face.py on main machine)
  * Trained LBPH face recognition model import (.yml + .json) + ON/OFF toggle
  * Lightweight NCNN YOLOv8n person detection with ON/OFF toggle (no PyTorch!)
  * Whisper ("help") voice detection with ON/OFF toggle -> active-low buzzer

All heavy AI features default to OFF at startup and unload when toggled OFF so
the Pi 4B stays cool and within its 2 GB RAM budget.

Run:
  ./venv/bin/python3 web_viewer.py --port 8080
"""

import argparse
import collections
import gc
import io
import json
import os
import re
import shutil
import textwrap
import threading
import time
import zipfile
from pathlib import Path

import numpy as np

from fastapi import FastAPI, File, Form, Query, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
import uvicorn

from config import BUZZER, CAMERA, GSM, LEDS, MIC, MODELS, REED, THERMAL, TRAINING, VOICE
from test_thermal import _get_bus, find_sensor, read_pixels, read_thermistor
from voice_trigger import resample_to_16k

app = FastAPI(title="RentSecure Sensor & AI Dashboard")

HERE = Path(__file__).resolve().parent
HTML_PATH = HERE / "web" / "index.html"
FACE_DATA_DIR = HERE / TRAINING["face_dir"]
FACE_MODEL_PATH = HERE / MODELS["face_recognizer"]
FACE_LABELS_PATH = HERE / MODELS.get("face_labels", "models/face_labels.json")
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_PHONE_RE = re.compile(r"^\+?\d{7,15}$")


# ---------------------------------------------------------------------------
# Thermal (AMG8833)
# ---------------------------------------------------------------------------
thermal_bus = None
thermal_addr = None
thermal_error = None
thermal_lock = threading.Lock()


def init_thermal():
    global thermal_bus, thermal_addr, thermal_error
    with thermal_lock:
        if thermal_bus is not None:
            try:
                thermal_bus.close()
            except Exception:
                pass
            thermal_bus = None
            thermal_addr = None
        try:
            bus = _get_bus(THERMAL["i2c_bus"])
            errors = {}
            addr = find_sensor(bus, THERMAL["addresses"], errors=errors)
            if addr is not None:
                thermal_bus, thermal_addr, thermal_error = bus, addr, None
            else:
                bus.close()
                detail = "; ".join("0x%02X: %s" % (a, m) for a, m in errors.items())
                thermal_error = "not found on I2C bus %d (%s)" % (
                    THERMAL["i2c_bus"], detail or "no response")
        except Exception as e:
            thermal_error = str(e)


# ---------------------------------------------------------------------------
# Microphone (INMP441) — single stream shared between meter & Whisper
# ---------------------------------------------------------------------------
mic_stream = None
mic_src_rate = MIC["sample_rate"]
mic_state = {"available": False, "rms": 0, "peak": 0, "error": None, "sample_rate": MIC["sample_rate"]}

voice_lock = threading.Lock()
voice_buffer = collections.deque(maxlen=48000 * 6)  # ~6s max @ 48kHz
voice_state = {
    "enabled": False,
    "loaded": False,
    "loading": False,
    "busy": False,
    "backend": None,
    "model": VOICE.get("whisper_model", "tiny.en"),
    "phrases": list(VOICE["phrases"]),
    "trigger_buzzer": True,
    "rms_gate": VOICE.get("whisper_rms_gate", 180),
    "last_heard": "",
    "last_heard_at": None,
    "last_trigger": None,
    "last_trigger_at": None,
    "last_latency_ms": None,
    "trigger_count": 0,
    "error": None,
}
voice_trigger_obj = None
voice_stop_event = threading.Event()
voice_thread = None
voice_last_trigger_ts = 0.0


def init_mic():
    global mic_stream, mic_src_rate
    try:
        import sounddevice as sd
    except ImportError:
        mic_state["error"] = "sounddevice not installed"
        return
    try:
        dev = None
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                name = d["name"].lower()
                if any(h.lower() in name for h in MIC["device_hints"] if h):
                    dev = i
                    break

        def callback(indata, frames, t, status):
            if status:
                return
            arr = indata[:, 0].astype(np.float32) if indata.ndim > 1 else indata.reshape(-1).astype(np.float32)
            arr -= np.mean(arr)
            arr = np.clip(arr * MIC["gain"], -32768.0, 32767.0)
            mic_state["peak"] = int(np.max(np.abs(arr)))
            mic_state["rms"] = int(np.sqrt(np.mean(arr * arr)))
            if voice_state["enabled"]:
                voice_buffer.extend(arr)

        try:
            mic_src_rate = MIC["sample_rate"]
            mic_stream = sd.InputStream(
                samplerate=mic_src_rate, channels=MIC["channels"],
                dtype="int16", callback=callback, device=dev, blocksize=1600)
            mic_stream.start()
        except Exception:
            info = sd.query_devices(dev) if dev is not None else sd.query_devices(kind="input")
            mic_src_rate = int(info["default_samplerate"])
            ch = max(1, min(int(info["max_input_channels"]), 2))
            mic_stream = sd.InputStream(
                samplerate=mic_src_rate, channels=ch,
                dtype="int16", callback=callback, device=dev, blocksize=int(mic_src_rate / 10))
            mic_stream.start()

        mic_state["available"] = True
        mic_state["sample_rate"] = mic_src_rate
        mic_state["error"] = None
    except Exception as e:
        mic_state["error"] = str(e)


# ---------------------------------------------------------------------------
# LEDs & Active-Low Buzzer
# ---------------------------------------------------------------------------
led_devices = {}
buzzer_dev = None
buzzer_lock = threading.Lock()
buzzer_alert_active = False


def led_get(color):
    if color not in led_devices:
        from gpiozero import LED
        led_devices[color] = LED(LEDS[color])
    return led_devices[color]


def buzzer_get():
    global buzzer_dev
    if buzzer_dev is None:
        from gpiozero import DigitalOutputDevice
        # active_high=False -> .on() drives GPIO LOW (sounds), .off() drives HIGH (silent)
        buzzer_dev = DigitalOutputDevice(
            BUZZER["gpio"],
            active_high=BUZZER.get("active_high", False),
            initial_value=False,
        )
    return buzzer_dev


def trigger_buzzer_alert(duration_sec=None):
    """Non-blocking alert beep using configured polarity (active-low safe)."""
    dur = float(VOICE.get("buzzer_alert_sec", 1.5) if duration_sec is None else duration_sec)

    def _run():
        global buzzer_alert_active
        with buzzer_lock:
            if buzzer_alert_active:
                return
            buzzer_alert_active = True
        try:
            b = buzzer_get()
            end = time.monotonic() + dur
            while time.monotonic() < end:
                b.on()    # active-low: GPIO LOW -> sounds
                time.sleep(0.25)
                b.off()   # active-low: GPIO HIGH -> silent
                time.sleep(0.15)
        except Exception as e:
            print("Buzzer alert error:", e)
        finally:
            try:
                if buzzer_dev is not None:
                    buzzer_dev.off()
            except Exception:
                pass
            with buzzer_lock:
                buzzer_alert_active = False

    threading.Thread(target=_run, daemon=True).start()


# ---------------------------------------------------------------------------
# Reed switch (door open/close)
# ---------------------------------------------------------------------------
reed_dev = None
reed_lock = threading.Lock()
reed_state = {"available": False, "door_open": False,
              "normally_open": REED.get("normally_open", True), "error": None}


def reed_get():
    global reed_dev
    if reed_dev is None:
        from gpiozero import Button
        reed_dev = Button(REED["gpio"], pull_up=True, bounce_time=0.05)
    return reed_dev


# ---------------------------------------------------------------------------
# Whisper Worker ("help" -> trigger active-low buzzer)
# ---------------------------------------------------------------------------
def _voice_worker():
    global voice_trigger_obj, voice_last_trigger_ts
    from voice_trigger import WhisperTrigger

    with voice_lock:
        voice_state["loading"] = True
        voice_state["error"] = None
    try:
        trig = WhisperTrigger(
            model_size=voice_state["model"],
            sample_rate=VOICE.get("sample_rate", 16000),
            phrases=voice_state["phrases"],
            cooldown=VOICE.get("cooldown_sec", 5.0),
            rms_gate=voice_state["rms_gate"],
            gain=MIC["gain"],
            cpu_threads=2,
        )
        with voice_lock:
            voice_trigger_obj = trig
            voice_state["backend"] = trig.backend
            voice_state["loaded"] = True
            voice_state["loading"] = False
    except Exception as e:
        with voice_lock:
            voice_state["loading"] = False
            voice_state["enabled"] = False
            voice_state["error"] = str(e)
        return

    chunk_sec = float(VOICE.get("whisper_chunk_sec", 3.0))
    need_samples = int(mic_src_rate * chunk_sec)
    voice_buffer.clear()

    while not voice_stop_event.is_set() and voice_state["enabled"]:
        if len(voice_buffer) < need_samples:
            time.sleep(0.2)
            continue
        # Drain chunk from buffer
        chunk = np.empty(need_samples, dtype=np.float32)
        for i in range(need_samples):
            try:
                chunk[i] = voice_buffer.popleft()
            except IndexError:
                chunk = chunk[:i]
                break
        if len(chunk) < int(mic_src_rate * 0.5):
            continue

        rms = float(np.sqrt(np.mean(chunk * chunk)))
        if rms < voice_state["rms_gate"]:
            continue

        audio_16k = resample_to_16k(chunk, mic_src_rate, 16000) / 32768.0
        with voice_lock:
            voice_state["busy"] = True
        t0 = time.monotonic()
        try:
            hit, text = trig.transcribe(audio_16k.astype(np.float32))
            dt_ms = round((time.monotonic() - t0) * 1000)
            now_str = time.strftime("%H:%M:%S")
            with voice_lock:
                voice_state["busy"] = False
                voice_state["last_heard"] = text
                voice_state["last_heard_at"] = now_str
                voice_state["last_latency_ms"] = dt_ms
            if hit:
                now = time.monotonic()
                if now - voice_last_trigger_ts >= VOICE.get("cooldown_sec", 5.0):
                    voice_last_trigger_ts = now
                    with voice_lock:
                        voice_state["last_trigger"] = hit
                        voice_state["last_trigger_at"] = now_str
                        voice_state["trigger_count"] += 1
                    print("[VOICE] TRIGGER '%s' (heard: '%s')" % (hit, text))
                    if voice_state["trigger_buzzer"]:
                        trigger_buzzer_alert()
        except Exception as e:
            with voice_lock:
                voice_state["busy"] = False
                voice_state["error"] = str(e)
            time.sleep(0.5)

    # Release model RAM when disabled
    with voice_lock:
        voice_trigger_obj = None
        voice_state["loaded"] = False
        voice_state["busy"] = False
    voice_buffer.clear()
    gc.collect()


# ---------------------------------------------------------------------------
# Camera + Shared Frame + AI Overlays
# ---------------------------------------------------------------------------
picam2 = None
camera_state = {"available": False, "error": None}
frame_lock = threading.Lock()
latest_frame = None  # latest BGR frame from picam2

# YOLO NCNN state
yolo_lock = threading.Lock()
yolo_detector = None
yolo_stop_event = threading.Event()
yolo_thread = None
yolo_state = {
    "enabled": False,
    "loaded": False,
    "loading": False,
    "backend": "ncnn",
    "model_path": None,
    "people_count": 0,
    "detections": [],
    "latency_ms": None,
    "error": None,
}

# Face Recognition state
face_lock = threading.Lock()
face_recognizer = None
face_stop_event = threading.Event()
face_thread = None
face_state = {
    "enabled": False,
    "model_loaded": False,
    "model_path": str(FACE_MODEL_PATH),
    "labels": {},
    "threshold": float(MODELS.get("face_threshold", 75.0)),
    "model_mtime": None,
    "model_size": None,
    "results": [],
    "error": None,
}


def init_camera():
    global picam2
    try:
        from picamera2 import Picamera2
    except ImportError:
        camera_state["error"] = "picamera2 not installed"
        return
    try:
        if not Picamera2.global_camera_info():
            camera_state["error"] = "no camera detected (check CSI ribbon / dtoverlay)"
            return
        picam2 = Picamera2()
        config = picam2.create_preview_configuration(
            main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"})
        picam2.configure(config)
        picam2.start()
        camera_state["available"] = True
        camera_state["error"] = None
    except Exception as e:
        camera_state["error"] = str(e)


def _refresh_face_meta():
    if FACE_MODEL_PATH.exists():
        st = FACE_MODEL_PATH.stat()
        face_state["model_size"] = st.st_size
        face_state["model_mtime"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))
    else:
        face_state["model_size"] = None
        face_state["model_mtime"] = None


def load_face_model():
    global face_recognizer
    from models import FaceRecognizer, load_labels_file
    if not FACE_MODEL_PATH.exists():
        face_state["model_loaded"] = False
        face_state["error"] = "no trained model imported yet"
        _refresh_face_meta()
        return False
    labels = load_labels_file(FACE_LABELS_PATH)
    rec = FaceRecognizer(
        model_path=FACE_MODEL_PATH,
        labels=labels,
        threshold=face_state["threshold"],
        size=MODELS.get("face_size", 200),
    )
    with face_lock:
        face_recognizer = rec
        face_state["model_loaded"] = True
        face_state["labels"] = {str(k): v for k, v in rec.labels.items()}
        face_state["error"] = None
        _refresh_face_meta()
    return True


def _yolo_worker():
    global yolo_detector
    from models import NCNNPersonDetector
    with yolo_lock:
        yolo_state["loading"] = True
        yolo_state["error"] = None
    try:
        det = NCNNPersonDetector(
            model_dir=MODELS.get("person_detector"),
            conf=MODELS.get("person_conf", 0.40),
            iou=MODELS.get("person_iou", 0.45),
            num_threads=MODELS.get("person_threads", 2),
        )
        with yolo_lock:
            yolo_detector = det
            yolo_state["loaded"] = True
            yolo_state["loading"] = False
            yolo_state["backend"] = det.backend
            yolo_state["model_path"] = det.model_path
    except Exception as e:
        with yolo_lock:
            yolo_state["loading"] = False
            yolo_state["enabled"] = False
            yolo_state["error"] = str(e)
        return

    while not yolo_stop_event.is_set() and yolo_state["enabled"]:
        with frame_lock:
            frame = None if latest_frame is None else latest_frame.copy()
        if frame is None:
            time.sleep(0.1)
            continue
        t0 = time.monotonic()
        try:
            dets = det.detect(frame)
            dt_ms = round((time.monotonic() - t0) * 1000)
            with yolo_lock:
                yolo_state["detections"] = dets
                yolo_state["people_count"] = len(dets)
                yolo_state["latency_ms"] = dt_ms
                yolo_state["error"] = None
        except Exception as e:
            with yolo_lock:
                yolo_state["error"] = str(e)
            time.sleep(0.5)
        # Small yield so MJPEG stream / web UI stay snappy
        time.sleep(0.05)

    with yolo_lock:
        if yolo_detector is not None:
            yolo_detector.close()
        yolo_detector = None
        yolo_state["loaded"] = False
        yolo_state["detections"] = []
        yolo_state["people_count"] = 0
        yolo_state["latency_ms"] = None
    gc.collect()


def _face_worker():
    while not face_stop_event.is_set() and face_state["enabled"]:
        with frame_lock:
            frame = None if latest_frame is None else latest_frame.copy()
        with face_lock:
            rec = face_recognizer
        if frame is None or rec is None:
            time.sleep(0.15)
            continue
        try:
            results = rec.recognize_faces(frame)
            with face_lock:
                face_state["results"] = results
                face_state["error"] = None
        except Exception as e:
            with face_lock:
                face_state["error"] = str(e)
            time.sleep(0.5)
        time.sleep(0.25)  # ~3-4 Hz face check is plenty and saves CPU

    with face_lock:
        face_state["results"] = []


def _placeholder_jpeg(text):
    import cv2
    frame = np.zeros((CAMERA["height"], CAMERA["width"], 3), dtype=np.uint8)
    lines = textwrap.wrap(str(text), width=42) or ["Camera not available"]
    y0 = max(40, CAMERA["height"] // 2 - (len(lines) - 1) * 16)
    for i, line in enumerate(lines):
        cv2.putText(frame, line, (20, y0 + i * 32),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    ok, buf = cv2.imencode(".jpg", frame)
    return buf.tobytes() if ok else b""


def camera_frames():
    """Yield MJPEG frames with optional cached YOLO & face-recognition overlays."""
    import cv2
    global latest_frame
    while True:
        if not camera_state["available"] or picam2 is None:
            jpeg = _placeholder_jpeg(camera_state.get("error") or "Camera not available")
            time.sleep(1.0)
        else:
            try:
                # Picamera2 format="RGB888" is already BGR byte order for OpenCV.
                bgr = picam2.capture_array()
                with frame_lock:
                    latest_frame = bgr

                vis = bgr
                if yolo_state["enabled"] or face_state["enabled"]:
                    vis = bgr.copy()
                    if yolo_state["enabled"]:
                        with yolo_lock:
                            dets = list(yolo_state["detections"])
                        for det in dets:
                            x1, y1, x2, y2, conf = det[0], det[1], det[2], det[3], det[4]
                            cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 230, 100), 2)
                            cv2.putText(vis, "person %.2f" % conf, (x1, max(18, y1 - 6)),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 230, 100), 2)
                    if face_state["enabled"]:
                        with face_lock:
                            fres = list(face_state["results"])
                        for r in fres:
                            x, y, w, h = r["box"]
                            col = (255, 200, 0) if r["match"] else (0, 90, 255)
                            cv2.rectangle(vis, (x, y), (x + w, y + h), col, 2)
                            cv2.putText(vis, "%s (%.0f)" % (r["name"], r["distance"]),
                                        (x, max(18, y - 6)),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 2)

                ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 72])
                if not ok:
                    raise RuntimeError("JPEG encode failed")
                jpeg = buf.tobytes()
                time.sleep(1 / 15)
            except Exception as e:
                jpeg = _placeholder_jpeg("Camera error: %s" % e)
                time.sleep(1.0)
        yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n")


# ---------------------------------------------------------------------------
# GSM (A7670C)
# ---------------------------------------------------------------------------
gsm_lock = threading.Lock()


def _gsm_open():
    import serial
    return serial.Serial(GSM["uart_port"], GSM["baudrate"], timeout=GSM["timeout"])


def _send_at(ser, cmd, wait=1.5, expect=(b"OK", b"ERROR", b">")):
    ser.reset_input_buffer()
    ser.write((cmd + "\r\n").encode())
    deadline = time.monotonic() + wait
    buf = bytearray()
    while time.monotonic() < deadline:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            buf.extend(chunk)
            if any(tok in buf for tok in expect):
                time.sleep(0.05)
                if ser.in_waiting:
                    buf.extend(ser.read(ser.in_waiting))
                break
    return buf.decode(errors="replace").strip()


def gsm_check():
    with gsm_lock:
        try:
            ser = _gsm_open()
        except Exception as e:
            return {"ok": False, "error": str(e), "results": []}
        checks = [
            ("AT", "Basic comms", "expect OK"),
            ("ATI", "Module identity", "shows model/firmware"),
            ("AT+CPIN?", "SIM status", "expect +CPIN: READY"),
            ("AT+CSQ", "Signal quality", "10+ = usable, 99 = no signal"),
            ("AT+CREG?", "GSM registration", "expect 0,1 or 0,5"),
            ("AT+CEREG?", "LTE registration", "expect 0,1 or 0,5"),
        ]
        try:
            results = []
            for cmd, label, hint in checks:
                results.append({"cmd": cmd, "label": label, "hint": hint,
                                "response": _send_at(ser, cmd)})
            return {"ok": True, "results": results}
        finally:
            ser.close()


def gsm_send(number):
    number = number.strip()
    if not _PHONE_RE.match(number):
        return {"ok": False, "error": "invalid phone number format"}
    with gsm_lock:
        try:
            ser = _gsm_open()
        except Exception as e:
            return {"ok": False, "error": str(e)}
        try:
            r1 = _send_at(ser, 'AT+CMGF=1')
            r2 = _send_at(ser, 'AT+CSCS="GSM"')
            if "OK" not in r1 or "OK" not in r2:
                return {"ok": False, "error": "SMS text mode failed: %s / %s" % (r1, r2)}
            prompt = _send_at(ser, 'AT+CMGS="%s"' % number, wait=3.0, expect=(b">", b"ERROR"))
            if ">" not in prompt:
                return {"ok": False, "error": "no '>' prompt: %s" % prompt}
            ser.write(("RentSecure test SMS\r\n").encode())
            ser.write(b"\x1a")
            deadline = time.monotonic() + 12.0
            buf = bytearray()
            while time.monotonic() < deadline:
                chunk = ser.read(ser.in_waiting or 1)
                if chunk:
                    buf.extend(chunk)
                    if b"OK" in buf or b"ERROR" in buf or b"+CMS ERROR" in buf:
                        break
            resp = buf.decode(errors="replace").strip()
            return {"ok": "ERROR" not in resp, "response": resp or "(no response within 12s)"}
        finally:
            ser.close()


def _has_module(name):
    try:
        __import__(name)
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# Core Routes
# ---------------------------------------------------------------------------
@app.get("/")
def index():
    try:
        return HTMLResponse(HTML_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return HTMLResponse("<h1>web/index.html not found</h1>", status_code=500)


@app.get("/stream")
def stream():
    return StreamingResponse(camera_frames(),
                             media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/api/status")
def api_status():
    gpio_ok = _has_module("gpiozero")
    gsm_ok = os.path.exists(GSM["uart_port"]) and _has_module("serial")
    gsm_err = None if gsm_ok else (
        "%s missing (enable UART)" % GSM["uart_port"]
        if not os.path.exists(GSM["uart_port"]) else "pyserial not installed"
    )
    return {
        "thermal": thermal_addr is not None,
        "mic": mic_state["available"],
        "camera": camera_state["available"],
        "leds": gpio_ok,
        "buzzer": gpio_ok,
        "buzzer_active_high": BUZZER.get("active_high", False),
        "reed": gpio_ok,
        "gsm": gsm_ok,
        "yolo": yolo_state["enabled"],
        "face_rec": face_state["enabled"],
        "voice": voice_state["enabled"],
        "errors": {
            "thermal": thermal_error,
            "camera": camera_state.get("error"),
            "mic": mic_state.get("error"),
            "gsm": gsm_err,
            "gpio": None if gpio_ok else "gpiozero not installed",
        },
    }


@app.get("/api/thermal")
def api_thermal():
    global thermal_error
    if thermal_addr is None:
        init_thermal()
        if thermal_addr is None:
            return {"available": False, "error": thermal_error or "thermal sensor not found"}
    with thermal_lock:
        try:
            pixels = read_pixels(thermal_bus, thermal_addr)
            arr = sorted(pixels)
            mid = len(arr) // 2
            ambient = (arr[mid - 1] + arr[mid]) / 2.0
            hot = sum(1 for t in pixels
                      if t >= ambient + THERMAL["hot_delta_c"] and t > THERMAL["hot_min_c"])
            return {
                "available": True, "pixels": pixels,
                "min": round(min(pixels), 1), "max": round(max(pixels), 1),
                "ambient": round(ambient, 1), "hot_pixels": hot,
                "thermistor": round(read_thermistor(thermal_bus, thermal_addr), 1),
            }
        except Exception as e:
            thermal_error = str(e)
            return {"available": False, "error": str(e)}


@app.get("/api/mic")
def api_mic():
    return mic_state


@app.post("/api/leds/{color}/{state}")
def api_led(color: str, state: str):
    if color not in LEDS:
        return JSONResponse({"error": "unknown color"}, status_code=400)
    if state not in ("on", "off"):
        return JSONResponse({"error": "state must be on/off"}, status_code=400)
    try:
        led = led_get(color)
        led.on() if state == "on" else led.off()
        return {"color": color, "state": state}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.post("/api/buzzer/{action}")
def api_buzzer(action: str):
    try:
        b = buzzer_get()
        ah = BUZZER.get("active_high", False)
        if action == "on":
            b.on()
            return {"state": "SOUNDING (%s)" % ("HIGH" if ah else "LOW")}
        if action == "off":
            b.off()
            return {"state": "SILENT (%s)" % ("LOW" if ah else "HIGH")}
        if action == "chirp":
            for _ in range(3):
                b.on()
                time.sleep(0.15)
                b.off()
                time.sleep(0.15)
            return {"state": "chirped (3x)"}
        return JSONResponse({"error": "action must be on/off/chirp"}, status_code=400)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/reed")
def api_reed():
    normally_open = REED.get("normally_open", True)
    try:
        r = reed_get()
        door_open = (not r.is_pressed) if normally_open else r.is_pressed
        with reed_lock:
            reed_state.update({"available": True, "door_open": door_open,
                               "normally_open": normally_open, "error": None})
    except Exception as e:
        with reed_lock:
            reed_state.update({"available": False, "error": str(e)})
    with reed_lock:
        return dict(reed_state)


@app.get("/api/gsm/check")
def api_gsm_check():
    return gsm_check()


@app.post("/api/gsm/send")
def api_gsm_send(number: str = Query(...)):
    return gsm_send(number)


# ---------------------------------------------------------------------------
# YOLO NCNN Routes
# ---------------------------------------------------------------------------
@app.get("/api/yolo")
def api_yolo_status():
    with yolo_lock:
        return dict(yolo_state)


@app.post("/api/yolo/toggle")
def api_yolo_toggle(enabled: bool = Query(...)):
    global yolo_thread
    if enabled:
        with yolo_lock:
            if yolo_state["enabled"]:
                return dict(yolo_state)
            yolo_state["enabled"] = True
            yolo_state["error"] = None
        yolo_stop_event.clear()
        yolo_thread = threading.Thread(target=_yolo_worker, daemon=True)
        yolo_thread.start()
    else:
        yolo_stop_event.set()
        with yolo_lock:
            yolo_state["enabled"] = False
            yolo_state["loading"] = False
    with yolo_lock:
        return dict(yolo_state)


# ---------------------------------------------------------------------------
# Face Data Collection Routes
# ---------------------------------------------------------------------------
def _list_face_dataset():
    people = []
    total = 0
    if FACE_DATA_DIR.exists():
        for d in sorted(p for p in FACE_DATA_DIR.iterdir() if p.is_dir()):
            count = sum(1 for f in d.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTS)
            people.append({"name": d.name, "count": count})
            total += count
    return {"people": people, "total": total, "dir": str(FACE_DATA_DIR)}


@app.get("/api/face/dataset")
def api_face_dataset():
    return _list_face_dataset()


@app.post("/api/face/capture")
def api_face_capture(name: str = Query(...)):
    import cv2
    from models import largest_face

    name = name.strip()
    if not _NAME_RE.match(name):
        return JSONResponse(
            {"ok": False, "error": "name must be 1-32 chars (letters, digits, _ or -)"},
            status_code=400,
        )
    if not camera_state["available"] or picam2 is None:
        return JSONResponse({"ok": False, "error": "camera not available"}, status_code=503)

    with frame_lock:
        frame = None if latest_frame is None else latest_frame.copy()
    if frame is None:
        try:
            frame = picam2.capture_array()
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

    face_box = largest_face(frame)
    out_dir = FACE_DATA_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = "%s_%d.jpg" % (name, int(time.time() * 1000))
    ok = cv2.imwrite(str(out_dir / fname), frame)
    if not ok:
        return JSONResponse({"ok": False, "error": "failed to save image"}, status_code=500)

    count = sum(1 for f in out_dir.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTS)
    return {
        "ok": True,
        "name": name,
        "file": fname,
        "count": count,
        "face_detected": face_box is not None,
    }


@app.post("/api/face/train")
def api_face_train():
    """Train the LBPH face model on-device (no laptop)."""
    from backend_client import BackendClient
    from device_identity import load_identity
    from train_on_device import train as train_faces

    def report(status, count=None):
        try:
            identity = load_identity()
            if identity:
                BackendClient.from_identity(identity).report_face_status(status, count)
        except Exception:
            pass

    report("in_progress")
    try:
        ok, msg, count = train_faces()
        report("trained", count) if ok else report("failed")
        if ok:
            load_face_model()
            _refresh_face_meta()
        return {"ok": True, "message": msg, "image_count": count}
    except Exception as e:
        report("failed")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@app.delete("/api/face/dataset/{name}")
def api_face_delete(name: str):
    if not _NAME_RE.match(name):
        return JSONResponse({"ok": False, "error": "invalid name"}, status_code=400)
    target = FACE_DATA_DIR / name
    if target.exists() and target.is_dir():
        shutil.rmtree(target)
    return {"ok": True, "dataset": _list_face_dataset()}


@app.get("/api/face/dataset/download")
def api_face_download():
    if not FACE_DATA_DIR.exists():
        return JSONResponse({"error": "no face dataset collected yet"}, status_code=404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(FACE_DATA_DIR.rglob("*")):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                arcname = Path("face") / p.relative_to(FACE_DATA_DIR)
                zf.write(p, arcname=str(arcname))
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="face_dataset.zip"'},
    )


# ---------------------------------------------------------------------------
# Face Recognition Model Import & Toggle Routes
# ---------------------------------------------------------------------------
@app.get("/api/face/model")
def api_face_model_status():
    _refresh_face_meta()
    with face_lock:
        return dict(face_state)


@app.post("/api/face/model")
async def api_face_model_import(
    model: UploadFile = File(...),
    labels: UploadFile = File(default=None),
    labels_json: str = Form(default=""),
):
    model_bytes = await model.read()
    if not model_bytes:
        return JSONResponse({"ok": False, "error": "empty model file"}, status_code=400)

    FACE_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_model = FACE_MODEL_PATH.with_suffix(".yml.tmp")
    tmp_model.write_bytes(model_bytes)

    # Validate before replacing active model
    try:
        import cv2
        if not hasattr(cv2, "face"):
            raise RuntimeError("cv2.face (LBPH) not available in this OpenCV build")
        test_rec = cv2.face.LBPHFaceRecognizer_create()
        test_rec.read(str(tmp_model))
    except Exception as e:
        tmp_model.unlink(missing_ok=True)
        return JSONResponse({"ok": False, "error": "invalid LBPH .yml model: %s" % e}, status_code=400)

    # Parse optional labels file or JSON string
    parsed_labels = None
    if labels is not None and labels.filename:
        raw_lbl = (await labels.read()).decode("utf-8", errors="replace").strip()
        if raw_lbl:
            try:
                parsed_labels = json.loads(raw_lbl)
            except Exception as e:
                tmp_model.unlink(missing_ok=True)
                return JSONResponse({"ok": False, "error": "invalid labels JSON: %s" % e}, status_code=400)
    elif labels_json.strip():
        try:
            parsed_labels = json.loads(labels_json)
        except Exception as e:
            tmp_model.unlink(missing_ok=True)
            return JSONResponse({"ok": False, "error": "invalid labels JSON: %s" % e}, status_code=400)

    tmp_model.replace(FACE_MODEL_PATH)
    if parsed_labels is not None:
        FACE_LABELS_PATH.write_text(json.dumps(parsed_labels, indent=2) + "\n", encoding="utf-8")

    try:
        load_face_model()
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

    with face_lock:
        return {"ok": True, "state": dict(face_state)}


@app.post("/api/face/toggle")
def api_face_toggle(enabled: bool = Query(...)):
    global face_thread
    if enabled:
        try:
            if face_recognizer is None:
                if not load_face_model():
                    return JSONResponse({"ok": False, "error": "import a trained .yml model first"}, status_code=400)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
        with face_lock:
            if not face_state["enabled"]:
                face_state["enabled"] = True
                face_stop_event.clear()
                face_thread = threading.Thread(target=_face_worker, daemon=True)
                face_thread.start()
    else:
        face_stop_event.set()
        with face_lock:
            face_state["enabled"] = False
            face_state["results"] = []
    with face_lock:
        return dict(face_state)


@app.post("/api/face/threshold")
def api_face_threshold(value: float = Query(..., ge=10.0, le=200.0)):
    with face_lock:
        face_state["threshold"] = float(value)
        if face_recognizer is not None:
            face_recognizer.threshold = float(value)
        return dict(face_state)


# ---------------------------------------------------------------------------
# Whisper Voice Detection Routes
# ---------------------------------------------------------------------------
@app.get("/api/voice")
def api_voice_status():
    with voice_lock:
        return dict(voice_state)


@app.post("/api/voice/toggle")
def api_voice_toggle(enabled: bool = Query(...)):
    global voice_thread
    if enabled:
        if not mic_state["available"]:
            return JSONResponse(
                {"ok": False, "error": mic_state.get("error") or "microphone not available"},
                status_code=503,
            )
        with voice_lock:
            if voice_state["enabled"]:
                return dict(voice_state)
            voice_state["enabled"] = True
            voice_state["error"] = None
        voice_stop_event.clear()
        voice_thread = threading.Thread(target=_voice_worker, daemon=True)
        voice_thread.start()
    else:
        voice_stop_event.set()
        with voice_lock:
            voice_state["enabled"] = False
            voice_state["loading"] = False
    with voice_lock:
        return dict(voice_state)


@app.post("/api/voice/buzzer")
def api_voice_buzzer(enabled: bool = Query(...)):
    with voice_lock:
        voice_state["trigger_buzzer"] = bool(enabled)
        return dict(voice_state)


@app.post("/api/voice/test-trigger")
def api_voice_test_trigger():
    trigger_buzzer_alert()
    return {"ok": True, "active_high": BUZZER.get("active_high", False)}


# ---------------------------------------------------------------------------
# Cleanup & Entrypoint
# ---------------------------------------------------------------------------
def cleanup():
    yolo_stop_event.set()
    face_stop_event.set()
    voice_stop_event.set()
    for led in led_devices.values():
        try:
            led.off()
        except Exception:
            pass
    if buzzer_dev is not None:
        try:
            buzzer_dev.off()   # active-low: HIGH = silent
        except Exception:
            pass
    if picam2 is not None:
        try:
            picam2.stop()
            picam2.close()
        except Exception:
            pass
    if mic_stream is not None:
        try:
            mic_stream.stop()
            mic_stream.close()
        except Exception:
            pass
    if thermal_bus is not None:
        try:
            thermal_bus.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="RentSecure sensor & AI web dashboard")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    init_thermal()
    init_mic()
    init_camera()
    try:
        load_face_model()
    except Exception:
        _refresh_face_meta()

    print("\nRentSecure sensor & AI dashboard")
    print("  open in a browser on the same network:")
    print("  http://<raspberry-pi-ip>:%d   (find the IP with: hostname -I)" % args.port)
    print("  buzzer polarity: active_high=%s (LOW=sound, HIGH=silent)\n"
          % BUZZER.get("active_high", False))
    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    finally:
        cleanup()


if __name__ == "__main__":
    main()

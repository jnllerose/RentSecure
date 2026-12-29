"""
RentSecure — sensor test wiring configuration
============================================

Single source of truth for which Raspberry Pi pins each sensor is wired to.

All pin numbers below are BCM (Broadcom) GPIO numbers — the same numbering
gpiozero and /boot/firmware/config.txt use. The comments show the physical
(1-40) header pin so you can double-check against your actual wires.

If you move a wire, edit ONLY this file, then re-read README.md's pin table
so the documentation and code stay in sync.

IMPORTANT — two wiring bugs are documented in README.md and must be fixed
before the mic and thermal tests can pass cleanly:
  1. INMP441 SD  -> must be on physical pin 38 (GPIO 20), NOT pin 28 (GPIO 1).
  2. AMG8833 INT -> must be on physical pin 22 (GPIO 25), or left unplugged,
                   NOT pin 25 (which is GND).
"""

# ---------------------------------------------------------------------------
# AMG8833 thermal array sensor (I2C)
# ---------------------------------------------------------------------------
THERMAL = {
    "i2c_bus": 1,          # I2C bus on a Raspberry Pi 4B is always bus 1
    "addresses": [0x69, 0x68],
    # 0x69 = default when the ADDR pin is left floating (your Violet = None)
    # 0x68 = when ADDR is tied to GND
    "frames": 10,          # how many 8x8 readings the test prints
    "interval": 0.5,       # seconds between readings (~2 Hz, like the real system)
    "hot_delta_c": 1.75,   # spatial fallback: pixel >= frame median + this (C)
    "baseline_delta_c": 1.5,  # per-pixel AWAY baseline: pixel >= empty_bg[i] + this (C)
    "hot_min_c": 25.0,     # ... and also above this absolute temperature (C)
    "hot_min_pixels": 3,   # minimum hot pixels to call it a "person-like" blob
    "confirm_window": 12,  # sliding window samples (~3.0 s at 4 Hz) needing >=2 hits
}

# ---------------------------------------------------------------------------
# Status LEDs (common cathode — the shared pin goes to GND)
# ---------------------------------------------------------------------------
LEDS = {
    "red":    5,   # physical pin 29  (NOTE: paper Table 4.1 uses GPIO 22/pin 15)
    "green":  23,  # physical pin 16
    "yellow": 27,  # physical pin 13
    # common cathode -> GND (physical pin 6)
}

# ---------------------------------------------------------------------------
# Active buzzer (3-pin module wired directly: VCC / I-O / GND)
# ---------------------------------------------------------------------------
BUZZER = {
    "gpio": 24,          # physical pin 18 (the module's I/O signal pin)
    "active_high": False,  # False = active-LOW (beeps when pin is LOW). Verify with test_buzzer.py.
    # VCC -> 3.3V (physical pin 1);  GND -> physical pin 20
}

# ---------------------------------------------------------------------------
# Magnetic reed switch (door/window entry detection)
# ---------------------------------------------------------------------------
REED = {
    "gpio": 4,              # physical pin 7 (GPIO 4)
    "normally_open": True,  # True = NO reed (closes when magnet near = door closed)
    # Wiring: one reed wire -> GPIO 4 (pin 7), other -> GND (pin 39 or 6).
    # Recommended: 10 kOhm pull-up from GPIO 4 to 3.3V (pin 1/17) + 1 kOhm series resistor.
}

# ---------------------------------------------------------------------------
# SIMCom A7670C 4G LTE GSM module (UART)
# ---------------------------------------------------------------------------
GSM = {
    "uart_port": "/dev/serial0",  # the Pi's primary UART
    "baudrate": 115200,           # A7670C default
    "timeout": 1.0,               # seconds to wait per AT response
}

# ---------------------------------------------------------------------------
# INMP441 I2S microphone
# ---------------------------------------------------------------------------
MIC = {
    "sample_rate": 16000,   # Vosk-friendly 16 kHz mono
    "channels": 1,
    "duration_sec": 5,      # how long to record in the test
    "gain": 3.0,            # software gain applied for the level check
    "device_hints": ["i2s", "snd_rpi", "sndrpigooglevoi", "googlevoicehat", "adau"],  # auto-detect
}

# ---------------------------------------------------------------------------
# OV5647 IR-cut camera (CSI)
# ---------------------------------------------------------------------------
CAMERA = {
    "width": 640,
    "height": 480,
}

# ---------------------------------------------------------------------------
# Training-image capture (home-owner face images only)
# ---------------------------------------------------------------------------
TRAINING = {
    "face_dir": "training/face",  # home-owner face images (recognition only)
    "face_crop_margin": 40,       # extra pixels around a detected face when cropping
    "face_size": 200,             # square grayscale face crop size (matches train_face.py)
}

# ---------------------------------------------------------------------------
# Voice wake-word ("help") detection
# ---------------------------------------------------------------------------
from pathlib import Path as _Path

_BASE_DIR = _Path(__file__).resolve().parent
_VOSK_DIR = _BASE_DIR / "models" / "vosk-model-small-en-us-0.15"

VOICE = {
    "engine": "vosk" if _VOSK_DIR.is_dir() else "whisper",  # prefer lightweight Vosk (capstone spec) when installed
    "vosk_model": "models/vosk-model-small-en-us-0.15",
    "phrases": ["help me", "please help", "call police", "emergency help", "intruder alert"],
    "vosk_min_conf": 0.78,       # minimum per-word Vosk confidence (filters muffled movie audio)
    "vosk_rms_gate": 1400,       # require clear in-room speech loudness (skips quiet TV/speakers)
    "whisper_model": "tiny.en",  # fallback English Whisper model for Pi 4B 2GB
    "whisper_chunk_sec": 3.0,    # seconds per audio chunk
    "whisper_rms_gate": 2400,    # require a clear, loud distress call above room noise
    "sample_rate": 16000,
    "cooldown_sec": 20.0,        # prevent rapid duplicate triggers
    "buzzer_alert_sec": 1.5,     # seconds to sound buzzer on standalone wake-word test
}

# ---------------------------------------------------------------------------
# Model loading (you train on a laptop, export, then load here)
# ---------------------------------------------------------------------------
MODELS = {
    "face_yunet": "models/face_detection_yunet_2023mar.onnx",
    "face_sface": "models/face_recognition_sface_2021dec.onnx",
    "face_embeddings": "models/face_embeddings.npz",    # OpenCV SFace 128-D embeddings (preferred)
    "face_sface_cosine_threshold": 0.42,                # strict cosine cutoff (dist <= 58.0)
    "face_recognizer": "models/face_recognizer.yml",    # legacy LBPH fallback if ONNX absent
    "face_labels": "models/face_labels.json",           # {"0": "owner"} label map
    "face_threshold": 70.0,                             # LBPH fallback threshold
    "face_size": 200,                                   # must match train_face.py
    "min_face_sharpness": 8.0,                          # calibrated for OV5647 (skips severe blur)
    "person_detector": "models/yolov8n_ncnn_model",     # lightweight NCNN YOLOv8n (320x320)
    "person_conf": 0.26,                                # tuned for close-up / partial-body entry
    "sprint_person_conf": 0.55,                         # single high-conf frame catches fast sprint entry
    "person_iou": 0.45,
    "person_threads": 2,                                # cap to 2 of 4 Pi cores
}

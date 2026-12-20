# RentSecure — Sensor Test Suite

A set of small, standalone Python scripts to verify each hardware component of the
RentSecure prototype **one at a time**, and to teach what each sensor's features and
parameters mean. There is **no AI here** — this is purely "is the hardware wired and
working" testing. The YOLO + Vosk AI layers come later (see `phase-2-ai-and-voice-guide`).

Run everything **on the Raspberry Pi 4B**, from inside this folder.

---

## 1. Quick start

```bash
# system packages (smbus + gpiozero + picamera2 are usually preinstalled on Pi OS)
sudo apt update
sudo apt install -y python3-smbus python3-gpiozero python3-picamera2

# Python packages
pip install numpy sounddevice pyserial opencv-python

# run the menu
cd sensor-tests
python3 sensor_test.py
```

Or run any test directly:

```bash
python3 sensor_test.py thermal
python3 test_thermal.py --frames 20
```

---

## 2. ⚠️ Fix these two wiring bugs first

Your wiring list has two problems that will stop the mic and thermal tests. Both are
the exact errors the Phase 1 wiring audit already flagged.

### Bug 1 — Mic SD wire is on the wrong pin
You wrote `Mic SD -> pin 28 (GPIO 20)`. But on the Raspberry Pi 4B:

| Physical pin | Actual BCM GPIO | Function |
| :--- | :--- | :--- |
| **28** | **GPIO 1** | `ID_SC` (HAT EEPROM I2C) — **NOT I2S** |
| **38** | **GPIO 20** | `PCM_DIN` — the correct I2S **data-in** |

→ Move the **blue SD wire to physical pin 38 (GPIO 20)**. The other mic pins you listed
(VDD→pin17, GND→pin14, SCK→pin12, WS→pin35, L/R→pin9) are correct.

### Bug 2 — Thermal INT wire is shorted to GND
You wired the thermal `INT` (gray) wire to **pin 25, which is GND** (not GPIO 25).

→ Move `INT` to **physical pin 22 (GPIO 25)**, or simply **leave it unplugged**.
The test reads temperature by polling I2C, so `INT` is not needed. Leaving it on GND
can damage the interrupt pin.

---

## 3. Corrected pin reference (your wiring, after the two fixes)

> **Full authoritative guide (colors, annotated 40-pin map, safety notes, pre-power
> checklist):** see [WIRING.md](./WIRING.md).

| Component | Signal | Physical pin | BCM GPIO | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Thermal** AMG8833 | VIN | 2 | — | ✅ 5V (verify breakout has an onboard LDO) |
| | GND | 30 | — | ✅ |
| | SDA | 3 | GPIO 2 | ✅ |
| | SCL | 5 | GPIO 3 | ✅ |
| | INT | **22** *(not 25!)* | GPIO 25 | ⚠️ fix, or leave off |
| | ADDR | — | — | ✅ floating → address `0x69` |
| **Mic** INMP441 | VDD | 17 | — | ✅ 3.3V |
| | GND | 14 | — | ✅ |
| | SCK (BCLK) | 12 | GPIO 18 | ✅ |
| | WS (LRCLK) | 35 | GPIO 19 | ✅ |
| | SD (DOUT) | **38** *(not 28!)* | GPIO 20 | ⚠️ fix |
| | L/R | 9 | — | ✅ tied low = left |
| **LEDs** | Red | 29 | GPIO 5 | ✅ works (paper Table 4.1 uses GPIO 22) |
| | Green | 16 | GPIO 23 | ✅ |
| | Yellow | 13 | GPIO 27 | ✅ |
| | Common cathode | 6 | — | ✅ GND |
| **Buzzer** | VCC | 1 | — | ✅ 3.3V |
| | I/O | 18 | GPIO 24 | ✅ |
| | GND | 20 | — | ✅ |
| **GSM** A7670C | VCC | 4 | — | ✅ 5V (add 470–1000µF cap) |
| | GND | 34 | — | ✅ |
| | Module TXD | 10 | GPIO 15 (Pi RX) | ✅ if crossover correct |
| | Module RXD | 8 | GPIO 14 (Pi TX) | ✅ if crossover correct |

---

## 4. What each test teaches you

### `test_thermal.py` — AMG8833 (8×8 thermal array)
- **Resolution** is only 64 pixels — each is one spot temperature in °C.
- **Field of view** ~60°, so a person is clearest at **1–2 m**.
- **`ambient`** = median of all 64 pixels (a robust room reference).
- **Hot-pixel rule** (`hot_delta_c`, `hot_min_c`, `hot_min_pixels` in `config.py`):
  a pixel counts as "hot" when it is ≥ ambient + 2.0°C **and** > 25.0°C. This is the
  same logic the real firmware uses to gate the camera.
- Look for a cluster of **`H`** characters in the ASCII grid when you stand in front.

### `test_mic.py` — INMP441 (I2S microphone)
- **I2S** is a 3-wire digital audio bus: `SCK` (bit clock), `WS` (word select), `SD` (data).
- **Peak / RMS** tell you how strong the signal is. On this mic, speech at 2 m is often
  very quiet, so the real Voice-SOS module applies **software gain** — `--gain` simulates it.
- Target: **RMS 1500–6000** during speech → ideal for Vosk later.

### `test_leds.py` — status LEDs
- **Common cathode** means one shared GND and one GPIO per color.
- Each LED is **active-high**: GPIO HIGH lights it through the 220 Ω resistor.
- Teaches the mapping to the real states: yellow=Home, green=Away, red=alarm/fault.

### `test_buzzer.py` — active buzzer
- A 3-pin buzzer module has an onboard transistor, so it can be **active-high** or
  **active-low**. This test drives the pin both ways and asks which one made it sound.
- Also catches a **5V-rated buzzer under-driven at 3.3V** (it will stay silent).

### `test_reed_switch.py` — magnetic reed switch (door open/close)
- Use the **normally-open (NO)** reed — the one that closes when the magnet is near.
- Wire one lead to GPIO 4 (pin 7), the other to GND (pin 39/6). Door closed = LOW,
  door open or wire cut = HIGH. Buzzes the buzzer when the door opens.

### `test_gsm.py` — A7670C (GSM/LTE)
- Walks the real **AT-command** startup sequence: `AT`, `ATI`, `AT+CPIN?` (SIM),
  `AT+CSQ` (signal), `AT+CREG?`/`AT+CEREG?` (registration).
- Teaches **UART crossover** (Pi TX→module RX, Pi RX→module TX) and the **voltage-level**
  question (3.3V vs 5V vs 1.8V) that the wiring audit raises.
- Optional `--send-to NUMBER` sends one real test SMS.

### `test_camera.py` — OV5647 (IR camera)
- Opens a **live preview stream** (no AI). Press `s` to snapshot, `q` to quit.
- Teaches the **CSI ribbon** connection and the fact that the image turns **monochrome**
  in the dark when the IR-cut filter switches — that's correct behavior.

---

## 5. Troubleshooting quick map

| Symptom | Fix |
| :--- | :--- |
| Thermal not found on I2C | `i2cdetect -y 1`; check SDA/SCL (pins 3/5) and 5V/GND |
| Mic records silence | Move SD wire to **pin 38** (GPIO 20) |
| Mic not listed (0 input devices) | Add `dtparam=i2s=on` + `dtoverlay=googlevoicehat-soundcard` to `/boot/firmware/config.txt`, then reboot |
| GSM `AT` gets no reply | Check TX/RX crossover + serial console disabled |
| Camera not detected | `dtoverlay=ov5647` + `camera_auto_detect=0`, re-seat ribbon, reboot |
| Buzzer silent both ways | Try buzzer VCC on 5V (pin 2) instead of 3.3V |
| LED won't light | Check anode GPIO + shared GND (pin 6) |

---

## 6. Web dashboard (browser, for headless/SSH use)

If you're only on a terminal (no monitor on the Pi), use the web dashboard — it streams
the camera feed to your browser and shows thermal/mic live:

```bash
pip install fastapi uvicorn
python3 web_viewer.py --port 8080
```

Then open `http://<raspberry-pi-ip>:8080` in a browser on the same network (get the Pi's
IP with `hostname -I`). It works over the Pi's own Wi-Fi hotspot too, and the page has no
external dependencies so it loads fully offline.

What it shows: **live camera stream** (MJPEG), **thermal heatmap**, **mic level meter**,
**LED toggle buttons**, **buzzer controls**, and an **AT-command GSM check + test SMS**.

---

## 7. Capture training data, voice trigger, and trained-model interface

These are the building blocks for the AI side — you train on your laptop, then load the
model back here (no training code lives in this folder).

**`capture_training.py`** — capture the **home owner's face** images for recognition:
```bash
python capture_training.py --name alice
python capture_training.py --name alice --auto 2 --count 30
```
- Saves to `training/face/<name>/`. Works headless over SSH with no OpenCV — it uses
  only picamera2 and saves JPEGs directly. Crop/label faces later on your laptop.
- Manual mode: press Enter to save, type `q` + Enter to quit. `--auto N` captures every
  N seconds.

**`test_person_detection.py`** — detect people with the **built-in COCO YOLO `person`
class** (no training) and draw bounding boxes:
```bash
python test_person_detection.py
python test_person_detection.py --conf 0.5
```

**`voice_trigger.py`** — detect the wake word **"help"** from the mic:
```bash
python voice_trigger.py                    # Vosk (recommended)
python voice_trigger.py --engine whisper   # faster-whisper comparison
```
- **Vosk** (default) is the right tool: lightweight streaming ASR, ~60–100 MB RAM,
  real-time on a Pi 4B, grammar-constrained to only listen for `help`/`help me`/
  `emergency` → very few false alarms.
- **Whisper** (faster-whisper) is more accurate on full sentences but is batch and heavy
  on a 2 GB Pi (~300–500 MB, seconds per chunk) — use it to compare, not for always-on.
- If Vosk's accuracy isn't enough, **sherpa-onnx** (Zipformer streaming + keyword spotting)
  is a faster/more accurate Pi-friendly upgrade.

**`models.py`** — inference for the owner face recognizer + built-in person detector:
- `FaceRecognizer` — loads a trained OpenCV LBPH `.yml` for the home owner (needs
  `opencv-contrib-python`).
- `PersonDetector` — built-in COCO YOLOv8n `person` detector with `.annotate()` for
  bounding boxes (no training; defaults to `yolov8n.pt`).
- `detect_faces()` / `largest_face()` — built-in Haar face detection (no model file).
- `load_face_recognizer()` / `load_person_detector()` — builders using `config.MODELS`.

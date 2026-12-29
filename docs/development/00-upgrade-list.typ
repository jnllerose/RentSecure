#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Comprehensive Upgrade List]
]
#align(center)[
  *Alignment guide from the original capstone manuscript to the current production build*
]
#v(1em)

This document summarizes every hardware, firmware, backend, mobile app, and
security upgrade made to RentSecure so the capstone manuscript and helper
materials stay fully aligned with the deployed system.

== 1. Hardware & Power Upgrades

- *5 V 3 A UPS via GPIO power bus (replaces USB-C wall adapter)* — the
  Raspberry Pi 4B (2 GB) is powered via a regulated 5 V 3 A external UPS wired
  to a star distribution bus feeding Pi Pins 2 & 4 (`5V`) and Pins 6 & 39
  (`GND`), A7670C GSM `VCC`/`GND` directly (with 470–1000 µF + 100 nF
  decoupling caps), and AMG8833 `VIN` (via onboard 3.3 V LDO). Because the UPS
  has no I2C fuel-gauge IC, battery percentage is intentionally omitted from
  telemetry.
- *Wiring corrections* — AMG8833 `INT` moved off GND (Pin 22 / unplugged);
  INMP441 `SD` moved to Pin 38 (`GPIO 20`); reed switch uses a Normally Open
  (NO) sensor in a fail-safe closed loop on `GPIO 4` (Pin 7); active-LOW buzzer
  on `GPIO 24` (Pin 18); red LED on `GPIO 5` (Pin 29).

== 2. Raspberry Pi Firmware (`device-firmware/`)

- *Instant heat-first `DOOR_WATCH` & consensus verification (`firmware.py`)* —
  in `AWAY` mode, a debounced door-open event enters *Stage 1 (`DOOR_WATCH`)*
  immediately (`t = 0 s`, camera stays OFF), polling AMG8833 at 4 Hz with a
  6-sample (~1.5 s) sliding window for as long as the door stays open (catching
  late/hesitant intruders) plus a 12 s post-close tail (catching quick-slip
  intruders). Once heat confirms (`>=2/6`), *Stage 2* pauses Voice SOS, opens
  OV5647, flushes 3 warmup frames, and runs sharpness-gated (Laplacian variance
  `>= 35`) consensus YOLOv8n + LBPH verification across all person boxes (also
  catching single high-confidence sprint frames `>= 0.55`). Confirmed owners
  auto-disarm to `HOME` and sync via `POST /api/device/mode`; unknown/masked
  persons trigger an immediate alarm (`0 s` extra wait); non-human heat filters
  silently and resumes `DOOR_WATCH` after an 8 s cooldown.
- *YuNet + SFace 128-D neural face recognition & IR compensation (`models.py`,
  `train_on_device.py`)* — automatic IR/low-light/magenta-cast detection
  converts dark/tinted IR frames to CLAHE-normalized grayscale-BGR before
  YOLOv8n (`person_conf = 0.26`). Face recognition upgraded from pixel-texture
  LBPH (which overlapped between owner and strangers under IR lighting) to
  OpenCV *YuNet* 5-point landmark alignment + *SFace* 128-D cosine embeddings
  (`face_embeddings.npz`, cosine cutoff `>= 0.42`, ~50–70 point separation
  between enrolled owners and strangers), gated strictly inside YOLO `person`
  bounding boxes (with CLAHE LBPH retained as fallback when ONNX models are
  absent).
- *8-second MP4 intrusion clips (`media.py`, `cloud.py`)* — on confirmed
  intrusion, the Pi uploads the verification snapshot and posts the alert
  immediately (`t = 0 s`), then records an 8 s `.mp4` clip via `PyavOutput`
  (H.264 @ 2 Mbps) and attaches `video_url` via `PATCH /api/device/events/{id}`
  (with offline SQLite queue fallback).
- *Live reed door status* — edge-triggered `POST /api/device/door` (0.25 s
  debounce) and periodic heartbeats update the Home Door `Open`/`Closed` status
  in real time.
- *GSM auto-sync & 30 s escalation (`gsm.py`, `cloud.py`, `rentsecure.service`)*
  — `--with-gsm` enabled in systemd; Pi syncs up to 5 contacts and alert
  settings every 60 s from `GET /api/device/config` (cached to
  `.synced_config.json` for offline resilience). Sends SMS to primary contact
  immediately, waits `acknowledgment_seconds` (default 30 s) checking for
  disarm, app `"I'm safe"` ack, or SMS `"OK"` reply, then escalates to the
  remaining contacts.
- *Voice SOS hardening (`voice_trigger.py`, `config.py`)* — prefers lightweight
  Vosk (~60–100 MB RAM) when installed, falls back to Whisper `tiny.en` (int8,
  2 threads, `condition_on_previous_text=False`, impulse rejection). Expanded
  keywords to `help me`, `emergency`, `call police`, `intruder`, `please help`,
  and `help` (requiring final Vosk result for single-word `help`). Pauses voice
  during verification and face capture; fixed duplicate Voice SOS event bug.
- *Bluetooth GATT control & authenticated LAN server (`ble_server.py`,
  `ble_protocol.py`, `local_server.py`)* — Soundcore-style always-available BLE
  provisioning, 1-tap pairing, Wi-Fi manager (`nmcli`), offline Home/Away
  control, buzzer test, factory reset/ownership transfer (`reset.py`), and
  BLE-token-authenticated LAN face preview (`ws://<lan_ip>:8081`).
- *Setup AP DHCP hardening (`setup_ap.py`, `setup_ap_install.sh`)* — fallback
  hotspot now enforces `listen-address=192.168.4.1`, `dhcp-authoritative`,
  `no-resolv`, captive DNS (`address=/#/192.168.4.1`), and clean `wlan0` IP
  assignment.
- *Live logic-flow debugger (`debug_flow.py`)* — browser + terminal diagnostic
  tool showing live annotated YOLO/LBPH video, 8×8 thermal heatmap, reed state,
  and frame-by-frame decision trace.

== 3. Cloud Backend (`BackEnd/`)

- *Per-user event isolation & history preservation* — `BroadcastEvent` rows are
  scoped to `owner_user_id`; unbinding or transferring a device
  (`DELETE /api/devices/{id}` or `POST /api/devices/{id}/transfer`) resets
  `DeviceState` while keeping all of the previous owner's historical events
  intact and invisible to the next buyer.
- *Local media fallback (`storage.py`, `uploads.py`, `device.py`)* — when
  `S3_BUCKET` is not configured, snapshots and 8 s `.mp4` clips upload via
  `POST /api/device/media/upload` and stream via HMAC-SHA256-signed
  `GET /api/uploads/file` (HTTP Range / 206 Partial Content supported).
- *Expo Push & live WebSockets (`push.py`, `notifications.py`, `events.py`,
  `face.py`)* — `POST /api/push-tokens` + Expo Push API dispatch on
  `Intrusion` / `Voice SOS`, `WS /api/events/ws` live alert stream,
  `WS /api/face-preview/ws` low-latency preview relay, and
  `POST /api/events/{id}/ack` (`"I'm safe"`).
- *Guided face enrollment & registered faces list (`face.py`, `devices.py`)* —
  live capture count, post-capture naming (`POST /api/face-enrollment/confirm`),
  cancel, `registered_faces` list on `GET /api/devices`, and face removal
  (`DELETE /api/face-enrollment/faces/{name}`).
- *Security & migrations* — `/metrics` now requires JWT auth; Alembic revision
  `c4e8a91b2d07` plus startup `_migrate_missing_columns()` keep SQLite and
  PostgreSQL deployments in sync.

== 4. Mobile App (`src/`)

- *Bluetooth Control Panel (`device-ble.tsx`, `ble.ts`, `hmac.ts`,
  `device-secrets.ts`)* — `react-native-ble-plx` client with SQLite secret
  storage, BLE scanning, 1-tap pairing, Wi-Fi manager, offline Home/Away toggle,
  LAN offline face registration, buzzer test, and ownership transfer reset.
- *Inline 8 s video playback & `"I'm safe"` (`events.tsx`)* — installed
  `expo-video` (`VideoView`) and added event acknowledgment buttons.
- *Live Home Door card (`index.tsx`)* — auto-refreshing `Open`/`Closed` badge
  from reed telemetry.
- *WebSocket live face preview & Registered Faces UI (`devices.tsx`)* —
  memoized `FacePreviewImage`, live `X / 50` progress bar, post-capture naming,
  and registered face list with removal.
- *Expo Push + WebSocket local alerts (`notifications.ts`)* — installed
  `expo-notifications`; registers remote Expo push tokens in Development/EAS
  builds and falls back to live WebSocket local notifications in Expo Go.

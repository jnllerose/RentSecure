#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — System Architecture]
]
#v(1em)

== 1. Overview

RentSecure is a hybrid edge-cloud IoT security system built from three tiers
plus direct local connectivity: a *device* (Raspberry Pi 4B 2 GB powered by an
external 5 V 3 A UPS via GPIO), a *cloud backend* (FastAPI + PostgreSQL on AWS),
and a *mobile app* (React Native / Expo). Detection, verification, local alarm,
and GSM SMS escalation execute on the Pi even without internet; Bluetooth Low
Energy (BLE) and local LAN WebSockets allow direct setup and offline control
when the user is near the unit.

#image("diagrams/architecture.png", width: 100%)

== 2. Component Responsibilities

#table(
  columns: (1.2fr, 3fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Layer*], [*Responsibilities*],
  [Device (Pi 4B)], [Heat-first sensor fusion (reed → AMG8833 thermal gate → IR-normalized YOLOv8n + person-gated CLAHE LBPH face), Voice SOS (Vosk/Whisper), 8 s MP4 clip recording, 4G LTE SMS escalation (auto-synced contacts), offline SQLite queue, BLE GATT control & Wi-Fi manager, BLE-token-authenticated LAN face server (`:8081`), fallback Setup AP],
  [Backend (AWS)], [JWT user auth & per-device auth, per-user event history & isolation, live door/mode telemetry, device config sync (contacts + settings), S3 or local HMAC-signed media serving, Expo Push dispatch, live WebSocket relays (`/api/events/ws`, `/api/face-preview/ws`), ownership transfer],
  [Mobile App], [Account auth, BLE device setup & offline control panel, Wi-Fi provisioning, QR/BLE pairing, live Home Door status & Home/Away toggle, live-preview guided face registration (50 frames + naming + face list), event timeline with inline 8 s MP4 playback & `"I'm safe"` acknowledgment, push & live notifications],
)

== 3. Key Design Decisions

+ *Privacy by design (heat-first gate)* — the OV5647 camera stays OFF unless
  the reed switch opens while armed *and* the AMG8833 confirms sustained body
  heat; snapshots and 8 s MP4 clips are saved only on confirmed intrusion.
+ *Offline-first & cellular resilience* — intrusion verification, local alarm,
  BLE Home/Away control, LAN face registration, and 4G LTE SMS escalation all
  work without internet access; events and video clips buffer in SQLite.
+ *Pi 4B 2 GB resource discipline* — NCNN YOLOv8n (~40 MB RAM, 2 threads),
  CLAHE LBPH, thread-capped `systemd` env vars (`OMP_NUM_THREADS=2`), and
  automatic Voice SOS pausing during camera verification and face capture.
+ *BLE + LAN hybrid local control* — BLE handles always-available setup,
  pairing, Wi-Fi config, and offline control; authenticated local Wi-Fi LAN
  handles high-FPS face registration video without saturating BLE bandwidth.
+ *History-preserving ownership transfer* — factory reset wipes all local owner
  data on the Pi and unbinds the device on AWS while keeping the previous
  owner's historical events intact and isolated from the new buyer.

== 4. Technology Stack

#table(
  columns: (1.3fr, 3.1fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Tier*], [*Stack*],
  [Device], [Python 3 (`picamera2`, `PyAV`, OpenCV contrib, `numpy`, `ncnn`, `gpiozero`, `sounddevice`, `vosk` / `faster-whisper`, `pyserial`, `dbus-next`, FastAPI/Uvicorn), BlueZ BLE GATT, `systemd`, `nmcli`, fallback `hostapd` + `dnsmasq`],
  [Backend], [FastAPI, SQLAlchemy, Alembic, PostgreSQL (SQLite in tests), S3 (`boto3`) + local HMAC media fallback, PyJWT, Argon2, `slowapi`, WebSockets, Expo Push API, Gunicorn/Uvicorn],
  [App], [React Native 0.88 / Expo SDK 58, `expo-router`, `expo-video`, `expo-notifications`, `expo-camera`, `expo-sqlite`, `react-native-ble-plx` (Development Build)],
)

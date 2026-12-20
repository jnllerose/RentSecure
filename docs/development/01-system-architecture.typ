#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — System Architecture]
]
#v(1em)

== 1. Overview

RentSecure is a three-tier system: a *device* (Raspberry Pi 4B), a *backend*
(FastAPI on AWS Lightsail), and a *mobile app* (React Native / Expo). The device
detects and verifies entry locally; the backend is the shared source of truth;
the app is the renter's control and notification surface.

#v(0.5em)
```text
+---------------------+            +---------------------------+
|   Mobile App (Expo) |   HTTPS    |  Backend (FastAPI, AWS)   |
|   React Native      | ---------> |  Lightsail                |
|  - register/login   |  Bearer    |  - JWT auth (argon2)      |
|  - QR device pairing|   JWT      |  - devices/events/contacts|
|  - arm/disarm       |            |  - settings / mode        |
|  - events/contacts  |            |  - S3 media (presigned)   |
|  - face status      |            |  - Alembic migrations     |
+---------------------+            +-------------+-------------+
                                               |  HTTPS
                                               |  X-Device-Id + X-Device-Key
                                   +-----------v-----------+
                                   |  Device (Raspberry Pi) |
                                   |  - reed / AMG8833      |
                                   |  - OV5647 / INMP441    |
                                   |  - GSM / buzzer / LEDs |
                                   |  - firmware state mach |
                                   |  - YOLO + LBPH + Whisper|
                                   |  - offline queue       |
                                   |  - AP + captive portal |
                                   +-----------------------+
```

== 2. Component responsibilities

#table(
  columns: (1.2fr, 3fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Layer*], [*Responsibilities*],
  [Device], [Sensor fusion (reed + thermal + camera), face/person detection, voice SOS, SMS escalation, local arming state machine, offline buffering, Wi-Fi provisioning, OTA self-update, QR pairing],
  [Backend], [User/device authentication, device + event + contact + settings persistence, security mode, media (S3), face-enrollment relay, health/metrics, migrations],
  [App], [Account sign-in, device binding (QR), arm/disarm, emergency contacts, event history + snapshots, settings, face status],
)

== 3. Key design decisions

+ *Privacy by design* — the camera runs only during verification; snapshots/video
  are captured only on a confirmed intrusion.
+ *Offline-first* — detection and SMS work without internet; events/media are
  buffered locally and flushed later.
+ *Lightweight models* — YOLOv8n via NCNN (~40 MB), LBPH face recognition, and
  Whisper `tiny.en` (int8), all within a Pi 4B 2 GB budget.
+ *Per-device identity* — each device authenticates with its own
  `device_id` + `secret`, not a shared key.
+ *On-device training* — face enrollment trains LBPH on the Pi itself, so
  renters without Wi-Fi (or a laptop) can still enroll.

== 4. Technology stack

#table(
  columns: (1.4fr, 3fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Tier*], [*Stack*],
  [Device], [Python 3 (picamera2, OpenCV, numpy, gpiozero, sounddevice, faster-whisper), NCNN YOLOv8n, LBPH, systemd, hostapd + dnsmasq],
  [Backend], [FastAPI, SQLAlchemy, Alembic, PostgreSQL, S3 (boto3), JWT (PyJWT), argon2, slowapi, gunicorn/uvicorn],
  [App], [React Native 0.88 / Expo 58, expo-router, expo-camera],
)

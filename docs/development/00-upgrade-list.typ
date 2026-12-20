#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Comprehensive Upgrade List]
]
#align(center)[
  *From the original sensor-test prototype to the production build*
]
#v(1em)

This document lists every upgrade made during development, organized by
component, so the manuscript can be aligned with the current system.

== 1. Backend

- *Authentication (new)* — `POST /api/auth/register`, `/login`, `/refresh`,
  `/logout`. Argon2 password hashing and JWT access + refresh tokens (refresh
  tokens are opaque, hashed at rest, and rotated on use).
- *Per-device credentials (replaces shared API key)* — each device has a
  `device_id` + `secret`; the backend verifies them per request
  (`X-Device-Id` / `X-Device-Key`), argon2-verified. The old single
  `DEVICE_API_KEY` ("change-me") is gone.
- *Database* — moved from SQLite to *PostgreSQL* in production (Docker Compose
  or a direct `deploy-direct.sh` install), with *Alembic migrations*
  (initial schema of 7 tables) replacing `create_all()`.
- *Media storage* — event snapshots/video go to *S3* via presigned uploads;
  presigned downloads are scoped to the user.
- *Device endpoints (new)* — `heartbeat`, `events`, `events/batch` (offline
  flush), `media/presign`, `face-images`, `face-model`, `face-status`,
  `firmware` (OTA).
- *Face enrollment endpoints (new)* — device uploads face images, the laptop
  downloads a ZIP for training, uploads the trained model, and the device
  downloads it back.
- *Observability* — `/health` (DB-aware, 503 on failure) and `/metrics`
  (user/device/event counts + uptime).
- *Rate limiting* — `slowapi` on login/register/refresh/logout and all device
  endpoints.
- *CI/CD* — GitHub Actions (pytest + SSH deploy to Lightsail).

== 2. Device firmware (Raspberry Pi)

- *Unified daemon* — `firmware.py` state machine
  (`HOME → EXIT_DELAY → AWAY → ENTRY_DELAY → VERIFYING → ALARM`) wired to
  cloud sync in `run.py`.
- *Device identity* — `device_identity.py` generates/stores a `device_id` +
  `secret` (0600 permissions).
- *Offline queue* — SQLite buffer that queues events *and* media, then flushes
  them as a single batch when connectivity returns.
- *OTA update* — device checks `/api/device/firmware` and self-updates.
- *Wi-Fi provisioning* — captive portal + access point (`RentSecure-Setup`),
  auto-broadcast when the Pi is *not associated* to any Wi-Fi (moved home /
  first boot), and stopped once associated.
- *QR pairing (new)* — the portal shows the device identity as a scannable QR;
  the app scans it (no SSH needed).
- *On-device face training (new)* — `train_on_device.py` trains LBPH directly
  on the Pi (~2 s, 150-image cap, offline).
- *Voice SOS* — Whisper `tiny.en` (faster-whisper, int8, 2 threads) as the
  default; Vosk kept as a streaming alternative.
- *Media capture* — snapshot (JPEG) and short video (H.264) on confirmed alarm.
- *GSM escalation* — A7670C SMS to up to 5 contacts with 30 s escalation.

== 3. Mobile app (Expo / React Native)

- *Authentication screens* — register / login / sign-out with JWT headers on
  every request.
- *Device provisioning* — Devices tab (register/list/remove), with *QR
  scanning* (`expo-camera`) for one-tap pairing.
- *Arm/disarm* — Home/Away mode control.
- *Face status* — per-device "not enrolled / training / trained" badge.
- *Event media* — intrusion snapshots render inline (S3 presigned download).
- *Contacts / events / settings* — full CRUD against the authenticated API.

== 4. Security

- JWT secret length enforced at startup (32+ chars) via `validate_security()`.
- Passwords (argon2), device secrets (argon2), refresh tokens (SHA-256) hashed.
- Rate limits; ORM SQL protection; CORS configurable; camera only during
  verification; media only on confirmed intrusion.

== 5. Deployment & evaluation

- Docker Compose *and* a no-Docker direct install (`deploy-direct.sh`).
- SUS evaluation kit (10-item questionnaire + protocol + 24-tester sheet).
- User manual and app run guide (PDFs).

== 6. Fixed along the way

- Buzzer polarity (active-low), reed-switch pin/NO wiring, mic I2S overlay,
  thermal INT pin, read-only filesystem, counterfeit SD card, Alembic setup,
  `reset.py` wiping shared models (now preserves YOLO + Haar cascade).

#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 18pt, weight: "bold")[RentSecure — Production Hardening & Cloud Deployment Plan]
]
#align(center)[
  *Status:* Plan · *Target:* professional, secure, production-ready \
  *Author date:* 2026-12-20 · *Companion deliverable:* PDF in a project subfolder
]
#v(1em)

== 1. Current State (what exists today)

#table(
  columns: (1fr, 2.4fr, 2.4fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Layer*], [*What exists*], [*Gaps*],
  [*Device* (Raspberry Pi 4B)], [`sensor-tests/` — sensor bring-up, web dashboard, reed/thermal/mic/leds/buzzer/GSM/camera tests, face capture, YOLO person detection (NCNN), Whisper/Vosk voice, LBPH face recognizer (`models.py`, `voice_trigger.py`, `web_viewer.py`)], [Not yet a unified, always-on firmware; no device identity, provisioning, OTA, or offline buffering],
  [*Backend*], [Cloned `RentSecure/BackEnd` — FastAPI, SQLite (`database/contacts.db`), endpoints for events/contacts/settings/mode/device-heartbeat/device-events, `X-API-Key` device auth], [SQLite (not prod), *no user auth*, `CORS *`, references legacy "Orange Pi", plaintext passwords],
  [*Mobile*], [Cloned `RentSecure/` — *two* Expo apps (`src/` and `FrontEnd/`), expo-router tabs, `expo-sqlite`], [Duplicated apps, no login screen, no push notifications],
  [*Database*], [`database/schema.sql` — users, contacts, `broadcasts_events`, `app_settings`, `device_state`], [SQLite; schema ≠ paper's 6-table MariaDB ERD; no migrations framework],
)

*Key decisions already made:* backend → *AWS Lightsail* (instance already provisioned, repo cloned there); production hardening is the goal.

== 2. Trigger Logic — VERIFIED ✓ (with face + video layers)

The truth table is correct and matches the paper's *"thermal AND YOLO" fusion* (Section 3.3.6):

#table(
  columns: 4,
  stroke: 0.6pt,
  inset: 6pt,
  [*Reed*], [*AMG8833 heat*], [*YOLO person*], [*Result*],
  [Closed], [—], [—], [*Idle*],
  [Open (Away)], [No], [No], [*Non-intrusion* — log only, silent],
  [Open (Away)], [Yes], [No], [*False alarm filtered* — log only, silent],
  [Open (Away)], [Yes], [Yes], [*Intrusion* — buzzer 60 s, red LED, snapshot, SMS],
)

*"User at home vs leaving" — the Home/Away (arming) mode.* The manuscript already answers the visitor question with its two modes (Section 3.3.6 + Table 3.5: "Door opens while disarmed (Home mode) → No alarm"):

- *Home (disarmed):* the user is present. A visitor opening the door triggers *no alarm* — the user receives visitors normally (optionally send a gentle non-alarm "door opened" notification).
- *Away (armed):* the user opens the app and taps *"Away"* when leaving — that tap _is_ the "I'm leaving home" action. The system arms; door open + heat + person → alarm. A 15 s *entry delay* lets the owner disarm when they return.

To make arming smoother than a manual tap (nice-to-haves, see Phase 9):

- *Auto-arm on geofence* — the phone leaving the home radius auto-arms; returning prompts to disarm (needs location permission).
- *Schedule* — arm/disarm on a user-defined schedule (e.g., night).
- *"Doorbell" while Home* — a non-alarm notification when the door opens while disarmed.

*One missing row to decide explicitly:* `Open + No heat + Person`. Under strict AND it is *non-intrusion (filtered)*. Recommended production rule:

- Default: *thermal AND YOLO* (both required) → catches only real warm humans.
- *Override:* if YOLO `person` confidence ≥ *0.70*, treat as intrusion even without heat (covers a person standing beyond the AMG8833's 1–2 m range). Make both thresholds configurable.

*Face-recognition layer (after YOLO confirms a person):*

#table(
  columns: (1.2fr, 2.5fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Face result*], [*Action*],
  [Registered (owner)], [Not an intrusion — log; offer "auto-disarm?" (owner forgot to disarm)],
  [*Unregistered / no face*], [*Intrusion* — snapshot + *short video clip (10–30 s)* as proof → buzzer, red LED, SMS/push],
)

- *Video is event-triggered only* (camera runs video for ≈10–30 s during a confirmed unregistered-face intrusion, then stops) — privacy preserved, no continuous recording.

*Full state-machine timing (from paper, keep in firmware):* arm → 30 s exit delay → armed; reed open → 15 s entry delay → 8 s verification window (AMG8833 @ 2 Hz: ≥3 px ≥2 °C above ambient & >25 °C across 2 frames) + OV5647 YOLO → verify → buzzer 60 s / SMS → *30 s escalation* if no "OK"/"I'm safe" (up to 5 contacts). Voice SOS works in both Home & Away (no photo, 30 s cooldown).

== 3. Target Production Architecture

```text
┌──────────────────────────────┐        ┌───────────────────────────────────┐
│  Device (Raspberry Pi 4B)     │  HTTPS │  AWS Lightsail (ap-northeast-1)    │
│  • firmware daemon (systemd)  │ ─────► │  • nginx + FastAPI (Docker)        │
│  • sensor fusion + YOLO       │        │  • PostgreSQL (Lightsail managed)  │
│  • face rec (on-device)       │ ◄───── │  • S3 (snapshots, video, models)   │
│  • voice SOS + GSM SMS        │  flush │  • Let's Encrypt / CloudWatch      │
│  • on-device SQLite (queue)   │        │                                    │
│  • setup AP (captive portal)  │        │                                    │
└──────────────────────────────┘        └───────────────┬───────────────────┘
                                                        │  HTTPS
                                ┌───────────────────────┴────────────────┐
                                │  Expo mobile app (single copy, EAS)     │
                                │  + optional web/admin dashboard         │
                                └─────────────────────────────────────────┘
```

- *Compute:* *AWS Lightsail Ubuntu instance* (Docker + nginx). Already provisioned — `ap-northeast-1`, `54.238.209.249`, repo already cloned there.
- *Database:* PostgreSQL (Lightsail managed database, or a Postgres container on the instance) replaces SQLite.
- *Object storage:* S3 for event snapshots, *short intrusion video clips*, and trained face models (presigned URLs; never streamed continuously — privacy).
- *On-device storage:* local *SQLite* on the Pi buffers events/video metadata when offline, then flushes to the backend when internet returns (no event loss).
- *Identity:* JWT for users (mobile/web), scoped per-device API keys.
- *Device lifecycle:* provision → bind → *transfer ownership* → unbind (rental turnover).

== 4. Phases (in execution order)

=== Phase 1 — Repo consolidation & foundation
+ Merge the two Expo apps (`src/` + `FrontEnd/`) into *one* app.
+ Restructure repo: `backend/`, `mobile/`, `device-firmware/`, `docs/`, `infra/` (monorepo with clear dirs).
+ Confirm `node_modules/` is gitignored (present locally but not committed).
+ Rename/remove legacy "Orange Pi" references → Raspberry Pi 4B.
+ Add `.env` handling, `.gitignore` for secrets, pre-commit hooks (lint/format).
+ Introduce a real migration tool (Alembic) instead of `CREATE TABLE IF NOT EXISTS`.

=== Phase 2 — Backend hardening (local first)
+ *User authentication:* register/login with hashed passwords (argon2), JWT access + refresh tokens.
+ *Device authentication:* per-device API keys (hashed at rest), scoped to device-only routes; key rotation.
+ Replace SQLite with *PostgreSQL* via SQLAlchemy + Alembic (local Postgres via Docker for parity).
+ Tighten input validation (Pydantic), rate limiting (slowapi), consistent error schema.
+ *Ownership & device model:* add a `devices` table (device id, owner, bound account, status) to support transfer.
+ Expand tests (pytest) to cover auth, device routes, escalation, and transfer.

=== Phase 3 — AWS (Lightsail) deployment
+ On the existing instance, Dockerize the backend and run it via docker-compose (FastAPI + nginx + Postgres).
+ PostgreSQL via *Lightsail managed database* (preferred) or a Postgres container + volume.
+ HTTPS: nginx reverse proxy + Let's Encrypt (certbot); open only 80/443 on the Lightsail firewall.
+ S3 bucket for snapshots/video/models (private; presigned upload/download).
+ Secrets via `.env` on the instance (or SSM Parameter Store) — never in git.
+ CI/CD (GitHub Actions → build image → SSH pull & restart on Lightsail).
+ Staging + production (separate instances or docker-compose profiles); smoke tests post-deploy.

=== Phase 4 — Device firmware productionization
+ Refactor `sensor-tests/` into one *`firmware/` daemon* with a real state machine (Idle → Armed → EntryDelay → Verifying → Alarm → Escalation → Idle), using §2 logic.
+ `systemd` service (`rentsecure.service`, `Restart=always`), watchdog, crash recovery; restore last mode after power loss.
+ *Device identity & provisioning:* factory-generate a device UUID + secret; store encrypted on the Pi.
+ *OTA update* channel (download signed firmware, verify, apply, rollback).
+ Face recognition *on-device inference* (LBPH/embedding) for privacy + offline; model updated via OTA.
+ *Intrusion video capture:* record a short clip (10–30 s) when an _unregistered_ face is detected; stop the camera when the clip ends.
+ *On-device SQLite + offline queue:* persist events/video metadata locally, retry-queue to the backend when offline, flush with idempotency when back online.
+ *Ownership transfer support:* on transfer, securely wipe local faces/events/settings and re-enter setup mode.
+ GSM SMS kept as the *offline escalation channel* (device sends SMS directly when cloud is unreachable).

=== Phase 5 — User onboarding, face enrollment & ownership transfer
*WiFi setup flow (new user):*
+ Unbox & power on → device boots into *setup mode*.
+ Device creates an AP *`RentSecure-Setup-XXXX`* (captive portal; hostapd + dnsmasq + a tiny web page on the Pi).
+ User's phone connects to the AP (or scans a QR) → page lists nearby Wi-Fi SSIDs.
+ User picks Wi-Fi + enters password → device connects, verifies internet.
+ Device registers with the backend (device UUID + setup token) and binds to the user's RentSecure account.
+ Device leaves setup mode → begins monitoring.

*Face enrollment flow:*
+ App → "Face setup" → user faces the device camera.
+ Device captures N varied frames (lighting/angles) → auto-cropped faces.
+ Images upload to S3 → serverless training job builds the face model.
+ Model pushed back to the device via OTA (on-device inference).
+ Add/remove faces and re-train anytime.

*Ownership transfer flow (rental turnover — a core feature):*
+ Old owner (renter) or landlord initiates *"transfer device"* in the app.
+ Backend *unbinds* the device from the old account.
+ Device *wipes* local faces/events/settings (privacy) and re-enters setup/transfer mode.
+ New owner runs the WiFi + bind flow and re-enrolls their face.
+ Old owner's cloud data is archived per retention policy (landlord may retain admin access).

=== Phase 6 — Device ↔ backend protocol
*Device → backend (HTTPS, API key):*
- `heartbeat` every 30 s: device id, firmware, mode, sensor health (reed/thermal/mic/camera/GSM), power, uptime, IP.
- `events`: type (`intrusion`, `voice_sos`, `non_intrusion`, `tamper`, `low_power`, `system_fault`), timestamp, details, confidence, snapshot + optional *video clip* → S3.
- `face_result`: label (owner vs unknown), distance, timestamp.
- `telemetry` (optional): RSSI, CPU/RAM, temperature.
- *Offline queue:* events/video stored locally and flushed when connectivity returns (idempotent by event id).

*Backend → device:*
- Mode (arm/disarm), settings (contacts, thresholds, delays, escalation), face-model/firmware OTA pointer, event ack, and *unbind/wipe (ownership transfer)*.

=== Phase 7 — Security hardening
+ TLS everywhere (device → Lightsail, app → Lightsail); optional cert pinning on device.
+ Passwords hashed (argon2); API keys hashed; secrets never in source or logs.
+ *Privacy by design:* camera only during verification; snapshots *and video* only on confirmed intrusion; S3 private + auto-expire; honor RA 10173.
+ Rate limiting, request size caps, ORM SQL protection, CSRF/CORS lockdown.
+ Audit logging; account lockout; secure device transfer (authorize both parties).

=== Phase 8 — Testing, monitoring, reliability
+ Backend: full pytest suite + integration tests against a test DB.
+ Device: mock-hardware tests + live field tests (reuse Table 3.5 scenarios), incl. offline-queue and transfer.
+ Cloud: CloudWatch metrics/alarms (API 5xx, heartbeat gaps → "device offline"), structured logs.
+ Load test the API; define SLOs (heartbeat, event/video ingest latency).
+ DR: Postgres snapshots (Lightsail), S3 versioning, backup/restore runbook.
+ Final SUS evaluation (24 testers) once integrated.

=== Phase 9 — Future improvements
Multi-entry-point support · iOS app · push notifications (FCM) · UPS/battery backup · better face model (ArcFace/embedding) · two-factor auth · remote diagnostics · multi-tenant landlord dashboard · auto-arm on geofence · arming schedules · "doorbell" notification while Home.

== 5. Improvements Found (from exploration)

- *No auth* — anyone on the network can hit the API. → Phase 2.
- *SQLite in production* — swap to PostgreSQL. → Phase 2/3.
- *`CORS *`* — restrict origins. → Phase 2/7.
- *Duplicated Expo apps* (`src/` + `FrontEnd/`). → Phase 1.
- *Plaintext password column* in `users`. → Phase 2.
- *No migration framework* (`CREATE TABLE IF NOT EXISTS`). → Phase 1 (Alembic).
- *Legacy "Orange Pi" naming* and schema drift vs the paper's 6-table ERD. → Phase 1.
- *Device trust* is a single shared API key; needs per-device keys + rotation. → Phase 2/4.
- *No push/notification* path to the app; SMS-only escalation. → Phase 9 (FCM).
- *No OTA / provisioning / offline buffering / ownership transfer* on the device. → Phase 4/5.

== 6. Deliverable

This plan is provided as a PDF (this document). It can be split as:
+ `01-architecture-and-trigger-logic.pdf`
+ `02-phases-and-task-order.pdf`
+ `03-user-onboarding-face-training-and-ownership-transfer.pdf`
+ `04-device-backend-protocol.pdf`
+ `05-improvements-and-risks.pdf`

== 7. Open Questions (minor — proceeding with recommended defaults)

- AWS region confirmed: *`ap-northeast-1`* (Lightsail already provisioned at `54.238.209.249`).
- Expected scale: fewer than 100 devices → a single Lightsail instance + managed Postgres is ample (add load balancer/scale when needed).
- Web/admin dashboard now or later: default *later*.
- Video retention policy (how long clips are kept in S3): default *30 days*, then auto-expire.

#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Security & Privacy Model]
]
#v(1em)

== 1. Authentication Across All Channels

#table(
  columns: (1.6fr, 3.4fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Channel*], [*Mechanism*],
  [App → Backend], [JWT HS256 access token + rotated opaque refresh token (SHA-256 hashed in DB, revoked on logout). Passwords hashed with Argon2. `/metrics` and all user APIs require JWT.],
  [Device → Backend], [Per-device `device_id` + `secret` (`X-Device-Id` / `X-Device-Key`), Argon2-hashed in `devices`. Stored on Pi in `.device_identity.json` (`0600`).],
  [App → Device (BLE)], [Once paired, `PAIR_INFO` locks out reads (`already_paired`) and every `CONTROL` write (`set_mode`, `wifi_connect`, `start_lan_preview`, `factory_reset`) requires an HMAC-SHA256 signature over a rotating single-use nonce (`HMAC(secret, nonce:cmd)`).],
  [App → Device (LAN)], [Local LAN face server (`:8081`) requires a short-lived random token (`15 min` TTL) minted over authenticated BLE (`start_lan_preview`) and revoked on stop/reset, blocking shared boarding-house Wi-Fi peers.],
)

== 2. Secrets, Rate Limits & Media Access

- `JWT_SECRET` (≥32 chars) enforced at startup by `validate_security()`.
- `slowapi` rate limits protect `/api/auth/*` (`5–60/min`) and device routes
  (`30–300/min`).
- Event snapshots and 8 s `.mp4` clips are scoped to `users/{user_id}/...`;
  when S3 is not configured, `GET /api/uploads/file` enforces HMAC-SHA256
  expiring signatures (`verify_local_signature`) and path-traversal checks.
- All database queries use parameterized SQLAlchemy ORM calls.

== 3. Privacy by Design & Ownership Transfer

- *Camera idle by default:* OV5647 stays OFF during idle and even during door
  openings until AMG8833 confirms human heat; snapshots and 8 s clips are
  captured only on confirmed intrusion.
- *On-device face privacy:* Face training (`train_on_device.py`) runs locally on
  the Pi without uploading raw face datasets to the cloud.
- *History-preserving ownership transfer:* Triggering `factory_reset` over
  authenticated BLE wipes `.device_identity.json`, `.synced_config.json`,
  `training/`, `models/face_*`, `offline_queue.db`, and `snapshots/` on the Pi
  while provisioning a fresh unpaired identity. On AWS, `POST /api/devices/{id}/transfer`
  removes the device binding and clears `device_state`, *keeping the previous
  owner's `broadcasts_events` history intact* and strictly isolated from the
  next owner.

== 4. Physical & Electrical Safety (5 V 3 A UPS via GPIO)

- Because GPIO 5 V powering bypasses USB-C protection, `WIRING.md` mandates
  multimeter verification (`4.95–5.15 V`), a 3 A fuse + optional 5.6 V TVS
  diode, a star power rail directly feeding the A7670C GSM module, and never
  connecting USB-C simultaneously.
- No reed-magnet factory reset trigger is enabled, preventing accidental or
  unauthorized resets from normal door operation.

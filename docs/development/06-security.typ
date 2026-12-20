#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Security Model]
]
#v(1em)

== 1. Authentication

#table(
  columns: (1.8fr, 3.2fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Actor*], [*Mechanism*],
  [User (app)], [JWT access token (HS256, 30 min) + opaque refresh token (30 days, rotated on use, revoked on logout). Passwords hashed with argon2.],
  [Device (Pi)], [Per-device `device_id` + `secret` sent as `X-Device-Id` / `X-Device-Key`; the secret is argon2-hashed at rest. No shared API key.],
)

== 2. Secrets & config

- `JWT_SECRET` must be 32+ characters — enforced at startup by
  `validate_security()` (fails fast otherwise).
- Secrets live in `.env` (gitignored) and are never committed or logged.
- Device identity is stored in `.device_identity.json` with `0600` permissions.
- Refresh tokens are SHA-256 hashed in the database (the raw token is shown once).

== 3. Rate limiting (`slowapi`)

#table(
  columns: (2.4fr, 1.6fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Limit*],
  [register], [5 / minute],
  [login / refresh / logout], [10–60 / minute],
  [device heartbeat], [120 / minute],
  [device events], [60 / minute],
  [device media presign / events batch], [30 / minute],
)

== 4. Data protection

- *SQL injection* — all persistence uses the SQLAlchemy ORM (parameterized).
- *Media* — S3 objects are private; access is via short-lived presigned URLs
  scoped to the owning user's prefix (`users/{user_id}/...`).
- *Input validation* — phone numbers (7–15 digits), password length (8+),
  filename sanitization on uploads (basename only).
- *CORS* — configurable via `CORS_ORIGINS` (default `*` for dev).

== 5. Privacy by design

- Camera runs only during verification; snapshots/video only on a confirmed
  intrusion.
- On-device face enrollment keeps face images on the Pi (no cloud upload);
  the cloud path is optional.
- Ownership transfer wipes the device's identity, face data, queue, and
  snapshots (`reset.py`) — shared models (YOLO, Haar) are preserved.

== 6. Threat notes (future)

- TLS everywhere (device → Lightsail, app → Lightsail) via nginx + certbot.
- Optional: certificate pinning on the device, account lockout, audit logging,
  two-factor auth, and S3 object auto-expiry.

#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Database Schema]
]
#v(1em)

== 1. Entity-Relationship Overview

#v(0.4em)
```text
users (1) ──< devices            (owner_user_id → user_id, SET NULL)
users (1) ──< refresh_tokens     (user_id → user_id, CASCADE)
users (1) ──< push_tokens        (user_id → user_id, CASCADE)
users (1) ──< broadcasts_events  (user_id → user_id, CASCADE; preserved on device transfer)

contacts, app_settings, device_state : device-synced configuration & live telemetry
```

== 2. Tables (8 Tables)

#table(
  columns: (1.6fr, 3.4fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Table*], [*Columns*],
  [`users`], [`user_id` PK, `full_name`, `phone_no` (unique), `password` (argon2), `created_at`],
  [`devices`], [`device_id` PK, `secret_hash` (argon2), `owner_user_id` FK→users, `name`, `created_at`, `face_status`, `face_image_count`, `face_label`, `face_profiles` (JSON array), `face_delete_target`, `face_updated_at`],
  [`broadcasts_events`], [`event_id` PK, `user_id` FK→users, `server_name`, `event_type`, `title`, `event_details`, `image_url`, `video_url`, `acknowledged_at`, `timestamp`],
  [`push_tokens`], [`id` PK, `user_id` FK→users, `token` (unique), `platform`, `created_at`, `updated_at`],
  [`refresh_tokens`], [`id` PK, `user_id` FK→users, `token_hash` (SHA-256, unique), `expires_at`, `created_at`, `revoked_at`],
  [`contacts`], [`id` PK, `full_name`, `contact_number`, `created_at`, `updated_at` (max 5)],
  [`app_settings`], [`setting_key` PK, `setting_value` (`intrusion_alerts`, `voice_sos_alerts`, `device_sounds`, `snapshot_alerts`, `acknowledgment_seconds`)],
  [`device_state`], [`id` PK (=1), `last_seen`, `firmware`, `mode`, `door_open`, `door_updated_at`],
)

== 3. Migration & Ownership-Transfer Notes

- Production uses *PostgreSQL*; local automated tests use SQLite.
- Managed by *Alembic* (`bf5f05dc1003` initial schema → `c4e8a91b2d07` adding
  `door_open`, `door_updated_at`, `video_url`, `acknowledged_at`, `face_label`,
  `face_profiles`, `face_delete_target`, and `push_tokens`), backed by an
  idempotent startup `_migrate_missing_columns()` safety check in `database.py`.
- *History preservation:* device-reported events are stored under the bound
  device's `owner_user_id`. Calling `DELETE /api/devices/{id}` or
  `POST /api/devices/{id}/transfer` removes only the `devices` binding and
  resets `device_state` (`mode`, `door_open`, `last_seen`), preserving all of
  the previous owner's `broadcasts_events` rows while keeping them isolated
  from the next owner.
- On the Pi, `offline_queue.db` (SQLite WAL) buffers unsent events, snapshot
  paths (`media_path`), and 8 s clip paths (`video_path`), and
  `.synced_config.json` caches contacts and settings for offline GSM SMS.

== 4. Entity-Relationship Diagram

#image("diagrams/database-erd.png", width: 100%)

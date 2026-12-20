#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Database Schema]
]
#v(1em)

== 1. Entity-relationship overview

#v(0.4em)
```text
users (1) ──< devices            (owner_user_id → user_id)
users (1) ──< refresh_tokens     (user_id → user_id)
users (1) ──< broadcasts_events  (user_id → user_id)

contacts, app_settings, device_state : standalone (service-wide)
```

== 2. Tables

#table(
  columns: (1.7fr, 3.3fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Table*], [*Columns*],
  [`users`], [`user_id` PK, `full_name`, `phone_no` (unique), `password` (argon2 hash), `created_at`],
  [`contacts`], [`id` PK, `full_name`, `contact_number`, `created_at`, `updated_at`],
  [`broadcasts_events`], [`event_id` PK, `user_id` FK→users, `server_name`, `event_type`, `title`, `event_details`, `image_url` (S3 key), `timestamp`],
  [`app_settings`], [`setting_key` PK, `setting_value`],
  [`device_state`], [`id` PK (=1), `last_seen`, `firmware`, `mode`],
  [`devices`], [`device_id` PK, `secret_hash` (argon2), `owner_user_id` FK→users, `name`, `created_at`, `face_status`, `face_image_count`, `face_updated_at`],
  [`refresh_tokens`], [`id` PK, `user_id` FK→users, `token_hash` (SHA-256, unique), `expires_at`, `created_at`, `revoked_at`],
)

== 3. Notes

- The production database is *PostgreSQL*; SQLite is used for local tests.
- Schema is managed by *Alembic* (initial revision `bf5f05dc1003`).
- `device_state` is a single-row table (id=1) holding the shared security mode
  and the device's last-seen/firmware.
- Device events are stored under a service user (`get_service_user_id`) so the
  device can write them with device credentials only.
- `devices.face_status` stores the on-device face-training state:
  `not_enrolled`, `in_progress`, `trained`, or `failed`.

== 4. Relationship diagram

#v(0.4em)
```text
            users
           ┌──────────────────────────────┐
           │ user_id (PK)                 │
           │ full_name / phone_no / pwd   │
           └──────┬──────────────┬────────┘
                  │              │
       owner_user_id          user_id
                  │              │
                  ▼              ▼
             devices        refresh_tokens        broadcasts_events
        ┌───────────────┐  ┌───────────────┐  ┌─────────────────────┐
        │ device_id(PK) │  │ id(PK)        │  │ event_id(PK)        │
        │ secret_hash   │  │ token_hash(U) │  │ user_id(FK→users)   │
        │ face_status   │  │ expires_at    │  │ event_type/title    │
        └───────────────┘  └───────────────┘  │ image_url/timestamp │
                                              └─────────────────────┘
```

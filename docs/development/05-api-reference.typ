#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — API & BLE Reference]
]
#v(1em)

User endpoints require `Authorization: Bearer <JWT>` (WebSockets pass `?token=<JWT>`).
Device endpoints require `X-Device-Id` and `X-Device-Key`.

== 1. Authentication & Push Tokens

#table(
  columns: (2.3fr, 1.1fr, 1.8fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/auth/register`], [POST], [full_name, phone, password → token pair],
  [`/api/auth/login`], [POST], [phone, password → token pair],
  [`/api/auth/refresh`], [POST], [rotate refresh_token → new pair],
  [`/api/auth/logout`], [POST], [revoke refresh_token],
  [`/api/push-tokens`], [POST / DELETE], [register / unregister Expo push token],
)

== 2. Devices & Ownership Transfer (User)

#table(
  columns: (2.3fr, 1.1fr, 1.8fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/devices`], [POST / GET], [bind device / list devices + `registered_faces`],
  [`/api/devices/{id}`], [DELETE], [unbind device (preserves event history)],
  [`/api/devices/{id}/transfer`], [POST], [release ownership & clear mode/door (preserves history)],
)

== 3. Events, Contacts, Settings & Live Status (User)

#table(
  columns: (2.3fr, 1.1fr, 1.8fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/events`], [GET / POST / DELETE], [user-scoped events (`image_url`, `video_url`, `acknowledged_at`)],
  [`/api/events/{id}/ack`], [POST], [`"I'm safe"` ack — stops Pi 30 s SMS escalation],
  [`/api/events/ws`], [WS], [live push of new `Intrusion` / `Voice SOS` events],
  [`/api/contacts`], [GET / POST / PUT / DELETE], [up to 5 emergency contacts (auto-synced to Pi)],
  [`/api/settings`], [GET / PUT], [alert toggles, `device_sounds`, `acknowledgment_seconds`],
  [`/api/mode`], [GET / PUT], [security mode (`Home` / `Away`)],
  [`/api/device/status`], [GET], [`status`, `last_seen`, `firmware`, `mode`, `door_open`, `alarm_active`],
  [`/api/device/silence`], [POST], [immediately silence Pi buzzer/siren (≤2 s online)],
)

== 4. Face Enrollment (User)

#table(
  columns: (2.4fr, 1.1fr, 1.7fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/face-enrollment`], [POST], [open live preview (`pending`)],
  [`/api/face-enrollment/start`], [POST], [start 50-frame guided capture (`capturing`)],
  [`/api/face-enrollment/confirm`], [POST], [supply `{name}` after capture → `training`],
  [`/api/face-enrollment/cancel`], [POST], [abort enrollment → `not_enrolled`],
  [`/api/face-enrollment/faces/{name}`], [DELETE], [remove person & queue Pi retrain],
  [`/api/face-preview` / `.../ws`], [GET / WS], [`?since=` HTTP fallback + 15 FPS WebSocket relay],
  [`/api/face-images` & `/api/face-model`], [GET / POST], [optional S3 cloud-training ZIP/model endpoints],
)

== 5. Device Endpoints (Raspberry Pi Credentials)

#table(
  columns: (2.5fr, 1.0fr, 1.7fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/device/heartbeat`], [POST], [`firmware`, `door_open`, `alarm_active`, `silenced` → returns `mode` & `silence_alarm`],
  [`/api/device/door`], [POST], [instant reed open/close update],
  [`/api/device/mode`], [POST], [sync local mode change (owner auto-disarm / BLE)],
  [`/api/device/config`], [GET], [returns synced `contacts` + `settings`],
  [`/api/device/events` & `.../batch`], [POST], [report events (triggers Expo Push)],
  [`/api/device/events/{id}`], [GET / PATCH], [check `acknowledged_at` / attach 8 s `video_url`],
  [`/api/device/events/{id}/ack`], [POST], [record SMS `"OK"` ack],
  [`/api/device/media/presign`], [POST], [S3 presigned PUT (503 when S3 unset)],
  [`/api/device/media/upload`], [POST], [direct local-disk media upload fallback (≤25 MB)],
  [`/api/device/face-status`], [GET / POST], [poll commands (`label`, `delete_face`) / report `faces`],
  [`/api/device/face-preview`], [POST], [upload raw `image/jpeg` (or JSON) preview frame],
  [`/api/device/firmware`], [GET], [OTA version + URL + SHA-256],
)

== 6. Media, Observability & Local BLE / LAN

- *Media & meta:* `GET /api/uploads/presign?key=` (S3 URL or HMAC-signed
  `/api/uploads/file` with HTTP Range support), `GET /health` (DB check),
  `GET /metrics` (JWT-authenticated).
- *BLE GATT Service (`7a6c0001-4b8e-4c9a-9f12-72656e747365`):* `STATUS` (`...0002`,
  Read/Notify), `PAIR_INFO` (`...0003`, Read unpaired only), `CONTROL` (`...0004`,
  Write HMAC-signed commands), `RESPONSE` (`...0005`, chunked Notify).
- *Local LAN Server (`http://<lan_ip>:8081`, BLE-issued `X-Lan-Token` / `?token=`):*
  `GET /api/status`, `WS /ws/face-preview`, `POST /api/face/start`,
  `POST /api/face/confirm`, `POST /api/face/cancel`, `DELETE /api/face/{name}`.

#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — API Reference]
]
#v(1em)

Auth: user endpoints use `Authorization: Bearer <JWT>`; device endpoints use
`X-Device-Id` + `X-Device-Key` headers.

== 1. Auth

#table(
  columns: (2.2fr, 1.4fr, 1.4fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/auth/register`], [POST], [name, phone, password → tokens],
  [`/api/auth/login`], [POST], [phone, password → tokens],
  [`/api/auth/refresh`], [POST], [refresh_token → new tokens (rotated)],
  [`/api/auth/logout`], [POST], [revokes refresh token],
)

== 2. Devices (user)

#table(
  columns: (2.2fr, 1.4fr, 1.4fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/devices`], [POST], [register (bind) device_id + secret + name],
  [`/api/devices`], [GET], [list devices + face status],
  [`/api/devices/{id}`], [DELETE], [unbind (ownership transfer)],
)

== 3. Events, contacts, settings, mode (user)

#table(
  columns: (2.2fr, 1.4fr, 1.4fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/events`], [GET/POST/DELETE], [list / create test / clear events],
  [`/api/contacts`], [GET/POST], [list / add emergency contacts],
  [`/api/contacts/{id}`], [PUT/DELETE], [edit / remove a contact],
  [`/api/settings`], [GET/PUT], [alert preferences, acknowledgment timeout],
  [`/api/mode`], [GET/PUT], [Home / Away security mode],
)

== 4. Device endpoints (device credentials)

#table(
  columns: (2.6fr, 1.2fr, 1.2fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/device/heartbeat`], [POST], [check-in, returns current mode],
  [`/api/device/events`], [POST], [report a single event],
  [`/api/device/events/batch`], [POST], [offline-queue flush (batch)],
  [`/api/device/media/presign`], [POST], [presigned S3 PUT for snapshot/video],
  [`/api/device/face-images`], [POST], [upload a face image (base64)],
  [`/api/device/face-model`], [GET], [download trained model + labels],
  [`/api/device/face-status`], [POST], [report on-device training status],
  [`/api/device/firmware`], [GET], [latest firmware + URL + checksum],
)

== 5. Face enrollment (user)

#table(
  columns: (2.4fr, 1.4fr, 1.2fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/face-images`], [GET], [download face images as a ZIP (for training)],
  [`/api/face-model`], [POST], [upload trained `face_recognizer.yml` + labels],
)

== 6. Media + meta

#table(
  columns: (2.4fr, 1.4fr, 1.2fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Endpoint*], [*Method*], [*Notes*],
  [`/api/uploads/presign`], [POST], [presigned upload for event media],
  [`/api/uploads/presign?key=`], [GET], [presigned download for an object key],
  [`/health`], [GET], [status + DB check + version + uptime],
  [`/metrics`], [GET], [user/device/event counts + uptime],
)

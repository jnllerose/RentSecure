#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Data Flow]
]
#v(1em)

== 1. Direction of Traffic

#table(
  columns: (1.6fr, 3.4fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Flow*], [*Payload*],
  [Device → Backend], [Heartbeat (`firmware`, `door_open`, every 30 s), instant door edge (`POST /api/device/door`), local mode sync (`POST /api/device/mode` on owner auto-disarm or BLE toggle), events + snapshot/8 s MP4 upload (`POST /api/device/events`, `PATCH .../events/{id}`, `events/batch`), face status + `registered_faces` list, raw JPEG face preview frames],
  [Backend → Device], [Desired security mode (`Home` / `Away`), synced contacts (≤5) & settings (`GET /api/device/config` every 60 s), app `"I'm safe"` event ack status, face enrollment commands (`pending`/`capturing`/`training`/`delete_face`), OTA metadata],
  [App ↔ Backend], [JWT auth, devices & ownership transfer, per-user events + `"I'm safe"` ack, contacts, settings, mode, device/door status, presigned/signed media URLs, Expo push tokens, WebSockets (`/api/events/ws`, `/api/face-preview/ws`)],
  [App ↔ Device (Local)], [BLE GATT (`STATUS`, `PAIR_INFO`, HMAC-signed `CONTROL`, chunked `RESPONSE`) for pairing, Wi-Fi setup, offline Home/Away, buzzer test, factory reset; BLE-token-authenticated LAN HTTP/WS (`:8081`) for offline face registration],
  [Device → Cellular], [A7670C 4G LTE SMS alert to primary contact, inbound `"OK"` reply polling, and 30 s escalation to remaining contacts],
)

#pagebreak()
== 2. Alarm / Intrusion Flow (Heat-First + 8 s Clip + Escalation)

#align(center)[#image("diagrams/alarm-flow.png", height: 22cm)]

#pagebreak()
== 3. Heartbeat, Live Door & Config Sync

#align(center)[#image("diagrams/heartbeat.png", width: 95%)]

#v(1em)
== 4. Guided Face Enrollment (Online WS & Offline LAN WS)

#align(center)[#image("diagrams/face-enrollment.png", width: 95%)]

#pagebreak()
== 5. Offline Queue (No Internet)

#align(center)[#image("diagrams/offline-queue.png", height: 21.5cm)]

#pagebreak()
== 6. Wi-Fi Provisioning (BLE Primary + Setup AP Fallback)

#align(center)[#image("diagrams/wifi-provisioning.png", height: 21cm)]

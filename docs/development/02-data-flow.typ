#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 7.5pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Data Flow]
]
#v(1em)

== 1. Direction of traffic

#table(
  columns: (1.6fr, 3.4fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Flow*], [*Payload*],
  [Device → Backend], [heartbeat (firmware, 30 s), events (intrusion / voice SOS / status), events/batch (offline flush), media presign → S3, face status, face images, face-model download],
  [Backend → Device], [security mode (Home/Away) returned by heartbeat, firmware (OTA) pointer],
  [App → Backend], [auth tokens, devices (register/list/remove), events, contacts, settings, mode, media download, face status],
  [Backend → App], [JWT tokens, events + snapshots, device/face status, presigned media URLs],
)

== 2. Alarm / intrusion flow

#image("diagrams/alarm-flow.png", width: 100%)

== 3. Heartbeat and mode sync

#image("diagrams/heartbeat.png", width: 100%)

== 4. Offline queue (no internet)

#image("diagrams/offline-queue.png", width: 100%)

== 5. Face enrollment (two paths)

#image("diagrams/face-enrollment.png", width: 100%)

== 6. Wi-Fi provisioning + QR pairing

#image("diagrams/wifi-provisioning.png", width: 100%)

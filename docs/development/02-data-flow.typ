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

#v(0.4em)
```text
Door opens (reed) ─▶ firmware ENTRY_DELAY ─▶ VERIFYING
                                            │
              ┌─────────────────────────────┤
              │  AMG8833 heat?  +  YOLO person?
              │        │                │
              │      yes              yes
              ▼        ▼                ▼
        (no heat / no person)   capture + LBPH face match
              │                        │
              ▼                        ├─ owner ─▶ log / stay disarmed
        log only (filtered)            └─ unknown ─▶ ALARM
                                            │
                                            ├─ buzzer (60 s) + red LED
                                            ├─ snapshot/video → S3
                                            ├─ SMS escalation (≤5, 30 s)
                                            └─ event → backend → app
```

== 3. Heartbeat and mode sync

#v(0.4em)
```text
Device ──POST /api/device/heartbeat──▶ Backend
  { firmware }                        (updates last_seen, reads mode)
Device ◀──{ mode: "Home"|"Away" }────  Backend
Device applies mode: Away → arm(), Home → disarm()
```

== 4. Offline queue (no internet)

#v(0.4em)
```text
[event + snapshot captured]
        │  send_event fails (offline)
        ▼
SQLite pending_events (event + media_path)
        │  connectivity returns
        ▼
flush(): upload media (presign → S3) → object_key
        │
        ▼
POST /api/device/events/batch  →  backend inserts all → delete queue rows
```

== 5. Face enrollment (two paths)

#v(0.4em)
```text
On-device (offline, default):
  capture_training.py ─▶ training/face/<name>/*.jpg
  train_on_device.py  ─▶ models/face_recognizer.yml + face_labels.json
                       ─▶ report face_status → backend → app badge

Cloud (online backup):
  device uploads images → S3
  laptop downloads ZIP → train_face.py → uploads model → S3
  device downloads model
```

== 6. Wi-Fi provisioning + QR pairing

#v(0.4em)
```text
Boot ─▶ (not associated to Wi-Fi?) ─▶ start AP "RentSecure-Setup"
                                    ─▶ serve portal :8081
                                    ─▶ show Wi-Fi form + pairing QR
Phone → AP → configure Wi-Fi → scan QR → app fills device_id + secret
Portal → release AP → nmcli connect → associated → stop AP/portal
```

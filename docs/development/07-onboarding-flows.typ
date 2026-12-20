#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Onboarding & Ownership Flows]
]
#v(1em)

== 1. First-time onboarding (renter)

#v(0.4em)
```text
  Power on Pi
      │  no Wi-Fi association?
      ▼
  Broadcast AP "RentSecure-Setup" + portal :8081
      │
      ▼
  Phone connects to AP → open http://192.168.4.1:8081/
      │
      ├─ configure Wi-Fi (scan → select → password)
      │
      └─ show pairing QR (device_id + secret)
             │
             ▼
  App → Devices → "Scan QR Code" → auto-fill → Register
             │
             ▼
  Enroll face:  capture_training.py → train_on_device.py
             │
             ▼
  App Devices tab → "Face trained"
             │
             ▼
  Add contacts → arm (Away) → protected
```

== 2. Ownership transfer (moving out)

#v(0.4em)
```text
  Old renter: App → Devices → Remove (DELETE /api/devices/{id})
      │
      ▼
  Device: python3 reset.py
      │   wipes .device_identity.json, face model, offline queue, training
      │   (preserves YOLO + Haar cascade)
      ▼
  Hand device to new renter
      │
      ▼
  New renter re-runs onboarding (Wi-Fi → QR → face)
```

== 3. Daily use

#v(0.4em)
```text
  Home (disarmed)  ◀── app toggle ──▶  Away (armed)
                                          │
                                     door opens → verify → (owner | alarm)
```

== 4. Failure / recovery

#table(
  columns: (2.4fr, 2.6fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Situation*], [*Behavior*],
  [No internet, Wi-Fi associated], [AP stays off; events buffered in SQLite, SMS still works over 4G],
  [No Wi-Fi association], [AP broadcasts + portal (re-provision)],
  [Backend unreachable], [events/media queue locally, flush on reconnect],
  [Device stolen/reset], [identity is local; without the secret it cannot impersonate the device],
)

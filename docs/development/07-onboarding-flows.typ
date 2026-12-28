#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Onboarding, Daily Use & Ownership Flows]
]
#v(1em)

== 1. First-Time Onboarding (Bluetooth-First)

#align(center)[#image("diagrams/onboarding.png", width: 100%)]

+ Power on the Pi via the 5 V 3 A UPS GPIO bus; `ble_server.py` advertises
  `RentSecure-XXXX`.
+ Open the app's *Bluetooth Control* panel (`device-ble.tsx`), scan, and
  connect.
+ Tap *1-Tap Pair Device* — reads `{device_id, secret}` over BLE, saves the
  secret locally in SQLite (`rentsecure_ble.db`), claims the Pi, and binds it
  to your cloud account.
+ Use *Wi-Fi Manager (via BLE)* to scan SSIDs and connect `wlan0` via `nmcli`
  without needing an access point.
+ Enroll authorized faces (50 frames via live AWS WebSocket or offline LAN
  `:8081` WebSocket → enter person's name → LBPH trained on-device) and verify
  them in the *Registered faces* list.
+ Add up to 5 emergency contacts (automatically synced to the Pi every 60 s for
  GSM SMS escalation) and switch to *Away* mode.

#pagebreak()
== 2. Ownership Transfer (Moving Out / Selling Unit)

#align(center)[#image("diagrams/ownership-transfer.png", height: 12.5cm)]

+ Current owner connects via *Bluetooth Control* and taps
  *Transfer Ownership / Factory Reset*.
+ App sends an HMAC-signed `factory_reset` over BLE and calls
  `POST /api/devices/{id}/transfer`.
+ Pi wipes local owner data, faces, cached contacts, queue, and snapshots, then
  provisions a fresh unpaired identity; shared YOLO/Haar models remain intact.
+ Previous owner retains full access to all historical intrusion events and
  clips in their account; the new buyer starts with an empty, isolated history.

== 3. Daily Use (Online & Offline)

- *Online:* Home tab shows live device connectivity, real-time *Home Door*
  (`Open`/`Closed`) reed status, and `Home`/`Away` toggle. Intrusion alerts
  trigger Expo Push / live WebSocket notifications, inline 8 s MP4 playback,
  an *"I'm safe"* button to halt GSM escalation, and GSM SMS to contacts.
- *Offline (no internet):* BLE Control Panel lets the owner arm/disarm, check
  live door/thermal/Wi-Fi status, and register faces over local Wi-Fi LAN
  (`:8081`); GSM SMS continues operating over 4G LTE while events & clips buffer
  in SQLite.

== 4. Failure & Recovery Matrix

#table(
  columns: (2.2fr, 2.8fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Situation*], [*System Behavior*],
  [Mains power outage], [5 V 3 A UPS keeps Pi & GSM running transparently without reboot],
  [Router WAN / internet down], [Wi-Fi LAN + BLE control + LAN face setup + 4G LTE SMS continue; events & 8 s MP4 clips buffer in SQLite and flush on reconnect],
  [Saved Wi-Fi gone / moved rooms], [Connect via BLE Wi-Fi Manager anytime (or fallback `RentSecure-Setup` AP with authoritative DHCP)],
  [App closed during intrusion], [Expo remote push (Development/EAS build) + GSM SMS escalation notify the user],
  [Unauthorized BLE / LAN peer nearby], [Paired BLE rejects unsigned commands; LAN `:8081` rejects requests without active BLE-issued session token],
)

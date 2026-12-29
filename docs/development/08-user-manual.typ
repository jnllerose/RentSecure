#set page(paper: "a4", margin: (x: 2cm, y: 2.1cm), numbering: "1 / 1")
#set text(size: 10pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 18pt, weight: "bold")[RentSecure — User Manual]
  #v(0.3em)
  #text(size: 10pt, fill: rgb("#555555"))[
    Privacy-Preserving Smart Security System · Standalone Android App & Raspberry Pi 4B Unit
  ]
]
#v(1em)

== 1. System Overview & Privacy Promise

RentSecure protects your room or rental unit using a *heat-first, privacy-first*
sensor pipeline:
- The IR camera (*OV5647*) stays *completely OFF* during idle time and even when
  the door opens unless the *AMG8833* thermal sensor confirms live body heat.
- All face recognition runs *100% locally* on the Raspberry Pi—your face photos
  are never uploaded to the cloud.
- Setup, Wi-Fi changes, offline Home/Away arming, and ownership transfer all
  work directly over *Bluetooth Low Energy (BLE)*—no Wi-Fi hotspot or physical
  reset button required.
- Even if your internet goes down, local alarms, BLE control, local LAN face
  enrollment, and *4G LTE SMS escalation* keep working automatically.

== 2. Hardware Indicators & Power Safety (5 V 3 A UPS via GPIO)

=== LED Status Guide

#table(
  columns: (1.4fr, 1.3fr, 2.5fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*LED*], [*Pattern*], [*Meaning*],
  [Green (`GPIO 23`)], [Steady ON], [*Home Mode (Standby / Disarmed)* — door sensor idle; Voice SOS active once paired (if enabled in Settings)],
  [Yellow (`GPIO 27`)], [Blinking], [*Exit Delay (30 s)* — arming countdown so you can leave and shut the door],
  [Yellow (`GPIO 27`)], [Steady ON], [*Away Mode (Armed)* — instant `DOOR_WATCH` ready when door opens],
  [Red (`GPIO 5`)], [Blinking + Buzzer], [*ALARM* — Intrusion or Voice SOS triggered (60 s siren + video + alerts)],
)

=== Wiring Migration & Critical UPS Safety Rules

If upgrading from USB-C wall power to the external *5 V, 3 A UPS* via GPIO
pins, every GPIO sensor signal wire stays on its original pin—only *4 power /
ground wires* move onto a star 5 V / GND bus (full 40-pin map in
`device-firmware/WIRING.md`):

#table(
  columns: (1.0fr, 1.4fr, 1.3fr, 2.3fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Pi Pin*], [*Old Sensor Wire*], [*New Connection*], [*Where Old Wire Moves*],
  [Pin 2 (`5V`)], [AMG8833 `VIN`], [UPS `5V (+)` Bus], [Move AMG8833 `VIN` to the UPS 5 V Bus (verify 3.3 V onboard LDO)],
  [Pin 4 (`5V`)], [A7670C GSM `VCC`], [UPS `5V (+)` Bus], [Move GSM `VCC` directly to UPS 5 V Bus (+ 470–1000 µF & 100 nF caps)],
  [Pin 6 (`GND`)], [LED Common Cathode], [UPS `GND (-)` Bus], [Move LED Common Cathode to free *Pin 25 (`GND`)* or GND Bus],
  [Pin 39 (`GND`)], [Reed Switch `GND`], [UPS `GND (-)` Bus], [Move Reed `GND` to free *Pin 25 (`GND`)* or GND Bus],
)

*Mandatory checks before turning ON the UPS:*
+ *NEVER plug a USB-C power cable* into the Pi while the GPIO 5 V UPS is
  connected.
+ Measure UPS output with a multimeter first: it must read *4.95 V – 5.15 V*
  (strictly ≤ 5.25 V) with Red (`+`) on Pins 2 & 4 and Black (`-`) on Pins 6 &
  39 (recommended: 3 A inline fuse).
+ Confirm `/boot/firmware/config.txt` includes `gpio=24=op,dh` so the
  active-LOW buzzer stays silent during boot and restarts.
+ Mount the magnetic reed switch (*Normally Open*) on the door frame and the
  magnet on the door so closing the door closes the switch.

#pagebreak()
== 3. Installing the Mobile App & Signing In

+ Copy `RentSecure-v1.0.0.apk` to your Android phone (Android 7.0+) and tap it
  to install (allow *"Install unknown apps"* if prompted).
+ Open *RentSecure* and tap *Register* (or *Sign In* if you already have an
  account) using your full name, phone number (7–15 digits), and an 8+ character
  password.
+ *Persistent login:* Your session is saved securely on your phone—you will stay
  signed in automatically across app restarts and even when opening the app
  offline to use Bluetooth Control. Only tapping *Sign Out* clears your session.
+ When prompted, allow *Nearby devices* (Bluetooth), *Camera* (for optional QR
  scanning), and *Notifications* (for live intrusion alerts).

== 4. First-Time Device Setup (Bluetooth)

A factory-fresh or reset RentSecure unit stays quietly in standby (no alerts
until paired) and advertises over Bluetooth as `RentSecure-XXXX` (where `XXXX`
is the first 4 characters of its Device ID):

+ Power on the Pi via the 5 V 3 A UPS and wait ~10 seconds until the *Green
  LED* turns steady ON.
+ Turn on *Bluetooth* on your phone. In the RentSecure app, open *Settings →
  Bluetooth Setup* (or *Devices → Bluetooth Control*).
+ Tap *Scan Nearby Devices* and tap your unit (`RentSecure-XXXX`) to connect.
  Live device telemetry (*Door Open/Closed*, *Mode*, *Wi-Fi*, *Thermal sensor*,
  *Registered Faces*) appears immediately.
+ Tap *1-Tap Pair Device*. The app reads the unit's unique secret over BLE,
  saves it on your phone, locks the Pi to you, and links it to your cloud
  account.
+ Scroll to *Wi-Fi Manager (via BLE)*, tap *Scan Wi-Fi*, choose your room/home
  Wi-Fi SSID, enter the Wi-Fi password, and tap *Connect Wi-Fi*. Once connected,
  the status card displays your Wi-Fi name and local LAN IP.
+ *(Optional)* Tap *Test Buzzer* to confirm the siren works cleanly.

== 5. Enrolling & Managing Authorized Faces

Authorized residents are recognized locally on the Pi so walking into your room
automatically disarms the alarm without needing your phone.

=== Recommended Enrollment Tips (Best Day & Night IR Accuracy)
- Enroll *50 frames per person* (the app collects 50 automatically over ~20–35 s
  and builds aligned 128-D *YuNet + SFace* neural face embeddings locally on
  the Pi).
- Stand at normal doorway distance (~0.6–1.5 m) facing the camera.
- Slowly turn your head slightly *left, right, slightly up, slightly down, and
  center* while frames are collected so multiple angles are captured.
- Avoid extreme glare directly behind your head; the Pi's neural alignment and
  IR/CLAHE person pipeline handle daytime RGB, twilight, and night IR
  automatically.

=== Online Enrollment (via Cloud)
+ Open *Devices* → tap *Enroll Face* to open the live camera preview.
+ Position your face clearly in view and tap *Start Capture* (live progress
  counter `X / 50`).
+ Once 50 frames finish, enter the resident's *Name* (e.g., `Edimar`) and tap
  *Confirm & Train*. The Pi trains the LBPH model locally in a few seconds and
  hot-reloads it immediately.

=== Offline Enrollment (via Bluetooth + Local Wi-Fi LAN)
+ Open *Bluetooth Control* while connected to the same Wi-Fi router (even with
  no internet access).
+ Tap *Open LAN Face Preview* — the Pi mints a short-lived authenticated LAN
  session token over BLE and streams low-latency live video directly over local
  Wi-Fi (`:8081`).
+ Follow the same *Start Capture (50 frames) → Enter Name → Confirm & Train*
  flow.

=== Viewing & Removing Registered Faces
- In *Devices* (or *Bluetooth Control → LAN Face Panel*), scroll to *Registered
  Faces* to view every enrolled person and their image count.
- Tap *Remove* beside any name to delete that resident and automatically retrain
  the on-device face model.

#pagebreak()
== 6. Emergency Contacts & Alert Settings

+ Open the *Contacts* tab and add up to *5 emergency contacts* (put yourself or
  your primary responder *first*—Contact \#1 always receives the immediate SMS).
+ Contacts and settings sync automatically to the Pi every 60 seconds and are
  cached locally so 4G LTE SMS works even if your Wi-Fi or internet goes down.
+ In *Settings*, configure:
  - *Intrusion Alerts* & *Voice SOS Alerts* (enable/disable SMS escalation)
  - *Device Sounds* (enable/disable the physical Pi buzzer)
  - *Acknowledgment Timer* (default *30 seconds* before escalating SMS from
    Contact \#1 to Contacts \#2–\#5)

== 7. Daily Operation (Home, Away & Intrusion Response)

=== Live Status Card & Quick Silence (*Home* Tab)
- Shows *Device Connectivity* (`Online` / `Offline`), real-time *Home Door*
  status (`Open` / `Closed` from the magnetic reed switch), a 1-tap *Silence
  Buzzer* control (plus a red *ALARM SOUNDING — Silence Buzzer Now* banner
  whenever the siren is active), the *Home / Away* toggle, and a direct
  *Bluetooth Control* shortcut.

=== Leaving Your Room (Arming `Away`)
+ Close the door (or prepare to exit) and tap *Away* in the app (or in
  *Bluetooth Control* if offline).
+ The Yellow LED blinks for the *30-second Exit Delay* so you can step out and
  close the door.
+ Once armed, the *Yellow LED* stays steady ON and the camera remains *OFF*.

=== What Happens When the Door Opens While Armed
+ *Instant Thermal `DOOR_WATCH` (`t = 0 s`, camera OFF):* The AMG8833
  continuously checks for human body heat for *as long as the door stays open*
  (catching intruders who wait outside before entering) plus a *12-second tail*
  after the door closes (catching quick-slip intruders). If no heat appears, the
  camera never turns on and the unit stays silent.
+ *Sharpness-Gated Face Verification (only after heat confirms):* The camera
  opens and checks up to 15 frames (~5 s), skipping motion-blurred frames and
  verifying faces strictly inside detected human bodies:
  - *Non-human heat (hot air/sunlight):* Silently filtered as a false alarm;
    resumes `DOOR_WATCH` after an 8 s cooldown.
  - *Registered owner verified:* Automatically *disarms to `Home` mode* (Green
    LED ON) and updates the mobile app—no alarm sounds!
  - *Unknown, masked, or unregistered person:* Triggers an *immediate alarm*:
    + Pi buzzer sounds & Red LED blinks for 60 seconds.
    + Verification snapshot + live alert push to the app immediately.
    + Pi records an *8-second MP4 video clip* and attaches it to the event in the
      *Events* tab (tap play to watch inline).
    + Primary emergency contact receives a 4G LTE SMS immediately.

=== Canceling Escalation (*"I'm safe"* / SMS `"OK"`)
- If an alert was a false alarm or you have already handled it, do any ONE of
  the following within the 30-second acknowledgment window to stop SMS
  escalation to your other emergency contacts:
  - Tap *"I'm safe · Silence buzzer & stop SMS"* on the alert card in the
    *Events* tab (or tap *Silence Buzzer* on the *Home* tab or in *Bluetooth
    Control*), *or*
  - Switch the device to *Home* (Disarm) in the app or via Bluetooth, *or*
  - Reply *`OK`* to the alert SMS from the primary contact's phone.

== 8. Voice SOS (Emergency Distress Phrases)

Once the device is paired, the built-in offline *Vosk* voice listener monitors
the room microphone in both *Home* and *Away* modes (no internet required).
Clearly say any of these phrases to trigger an immediate Voice SOS alert +
snapshot + Push + 4G SMS escalation:

#align(center)[
  `help me` · `please help` · `call police` · `emergency help` · `intruder alert`
]

- When a Voice SOS alarm triggered in *Home* mode finishes its 60-second timer,
  the device safely returns to *Home* mode (it does not unexpectedly arm to
  *Away*).
- A 15-second cooldown prevents duplicate alerts from repeated calls.

#pagebreak()
== 9. Offline & Power-Outage Operation

#table(
  columns: (1.8fr, 3.4fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Condition*], [*How RentSecure Continues Protecting You*],
  [Mains power outage], [5 V 3 A UPS keeps the Pi, sensors, and 4G GSM running transparently without rebooting],
  [Internet / WAN down], [Intrusion verification, buzzer, 4G LTE SMS escalation, Bluetooth Home/Away control, and local Wi-Fi LAN face registration all keep working; events & 8 s MP4 clips buffer in SQLite and upload automatically once internet returns],
  [Moved to a new Wi-Fi], [Open *Bluetooth Control → Wi-Fi Manager* anytime to scan and connect the new network],
)

== 10. Moving Out / Transferring Ownership (Factory Reset)

When moving out or selling your RentSecure device:
+ Connect to the unit in *Bluetooth Control*.
+ Tap *Transfer Ownership / Factory Reset* and confirm.
+ RentSecure automatically:
  - Wipes the Pi's local device secret, all enrolled face images/models, cached
    emergency contacts, offline queue, snapshots, and saved Wi-Fi networks.
  - Provisions a brand-new unpaired Bluetooth identity (`RentSecure-YYYY`).
  - Unbinds the device from your cloud account while *preserving all of your
    past intrusion events and video clips* in your account (completely invisible
    to the next owner).
+ The new owner simply installs the app, scans Bluetooth, taps *1-Tap Pair
  Device*, connects their Wi-Fi, and starts with a clean, isolated history.

== 11. Troubleshooting Quick Reference

#table(
  columns: (1.9fr, 3.3fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Symptom*], [*Solution*],
  [Can't find `RentSecure-XXXX` in BLE scan], [Ensure phone Bluetooth is ON, grant *Nearby devices* permission (Android 12+) or *Location* (Android ≤ 11), and wait ~10 s after Pi power-on],
  [Buzzer beeps briefly during Pi boot], [Ensure `gpio=24=op,dh` is set in `/boot/firmware/config.txt` for active-LOW buzzers],
  [Face not recognized at night], [Re-enroll 50 frames covering 5 slight head angles under normal doorway lighting; stand 0.6–1.5 m from the camera],
  [App says offline when on Wi-Fi], [Check *Bluetooth Control* status card to confirm the Pi's Wi-Fi SSID & LAN IP; verify AWS backend is reachable],
  [No SMS received on intrusion], [Check SIM card credit/signal on A7670C, confirm at least 1 contact is added in *Contacts* (syncs every 60 s), and check `vcgencmd get_throttled` is `0x0`],
)

#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8.5pt)

#align(center)[
  #text(size: 18pt, weight: "bold")[RentSecure — User Manual]
]
#align(center)[
  *Portable, no-drill room security for renters*
]
#v(1em)

== 1. What is RentSecure?

RentSecure is a small security device you place near your door. It detects when
the door opens (magnetic reed switch), verifies who is there (thermal sensor +
camera + face recognition), and alerts you and your emergency contacts — even
without internet, using SMS over 4G.

It is designed for renters: no drilling, no wiring into the building, and easy
to take with you when you move.

== 2. What you need

+ The RentSecure device (Raspberry Pi + sensors).
+ A phone with the RentSecure app.
+ (Recommended) your home Wi-Fi.

== 3. First-time setup

=== 3.1 Connect the device to Wi-Fi

1. Power on the device.
2. If it has no saved Wi-Fi, it broadcasts a Wi-Fi network named
   `RentSecure-Setup`.
3. On your phone, connect to that network, then open `http://192.168.4.1:8081/`.
4. Choose your home Wi-Fi, enter its password, and connect.
5. The device joins your Wi-Fi and starts monitoring.

=== 3.2 Install and sign in to the app

1. Install the RentSecure app on your phone.
2. Open it and tap *Register*.
3. Enter your full name, phone number, and a password (8+ characters).
4. Sign in.

=== 3.3 Register (bind) your device

1. During Wi-Fi setup, the device's setup page shows a *pairing QR code*.
2. In the app, open the *Devices* tab and tap *Scan QR Code*.
3. Point your camera at the QR — the device ID and secret fill in automatically.
4. (Optional) Enter a name (e.g. "Front door") and tap *Register Device*.

*No camera?* Pair manually: run `python3 device_identity.py` on the device
(over SSH) and type the printed device ID and secret.

=== 3.4 Enroll your face

1. On the device, capture face images:
   ```text
   python3 capture_training.py --name owner
   ```
   Follow the prompts; capture yourself from a few angles and lighting.
2. Train the model on the device (about 2 seconds):
   ```text
   python3 train_on_device.py
   ```
3. In the app *Devices* tab, your device should now show *"Face trained"*.

=== 3.5 Add emergency contacts

1. In the app, open the *Contacts* tab.
2. Add up to 5 trusted phone numbers. These receive SMS alerts during an alarm.

== 4. Daily use

=== 4.1 Arming and disarming

+ *Home Mode* — you are home; the system is disarmed. Visitors do not trigger
  an alarm.
+ *Away Mode* — you are leaving; the system is armed. Opening the door triggers
  verification.

To change mode, open the app *Home* tab and tap *Home* or *Away*.

=== 4.2 What happens during an intrusion

When the door opens while *Away*:

1. The device checks for heat and a person (thermal + camera).
2. If a person is present but the face is *not* recognized as the owner:
   + The buzzer sounds.
   + The red LED blinks.
   + A snapshot is captured.
   + An SMS alert is sent to your contacts (escalating every 30 seconds).

=== 4.3 Voice SOS

Say *"help"* near the device to trigger an emergency alert, even while at home.

== 5. Viewing events

Open the *Events* tab to see your security history (intrusions, voice SOS, and
device status changes).

== 6. Moving out (ownership transfer)

1. In the app *Devices* tab, tap *Remove* on your device.
2. On the device, run:
   ```text
   python3 reset.py
   ```
   This wipes your face data and history (privacy).
3. The next renter re-runs the setup (Sections 3.3–3.4).

== 7. Troubleshooting

+ *Device shows offline* — check power and Wi-Fi.
+ *Face not recognized* — re-enroll in better lighting (Section 3.4).
+ *Buzzer sounds constantly* — check the buzzer wiring (active-low module).
+ *No SMS* — confirm the GSM module has a SIM and signal.

== 8. Privacy

RentSecure is privacy-preserving by design: the camera is used only during
verification, and snapshots are taken only on a confirmed intrusion. Your face
images are stored and trained on-device (not sent to the cloud) when using
on-device enrollment.

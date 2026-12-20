#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Device Firmware]
]
#v(1em)

== 1. State machine

#v(0.4em)
```text
          (disarm / Home)                (arm / Away + exit delay)
     ┌───────────────────────────────────────────────────────────┐
     ▼                                                           │
  [ HOME ] ──exit_delay──▶ [ EXIT_DELAY ] ──done──▶ [ AWAY ]     │
     ▲                                                 │         │
     │                                           door opens      │
     │                                                 ▼         │
     │                                         [ ENTRY_DELAY ]   │
     │                                                 │ done    │
     │                                                 ▼         │
     │                                         [ VERIFYING ] ────┘
     │                                              │
     │              ┌───────────────────────────────┤
     │              │ face = owner                  │ face = unknown
     │              ▼                               ▼
     └────── (log / stay disarmed)            [ ALARM ]
                                     buzzer + LED + snapshot + SMS
                                              │ alarm_duration
                                              ▼
                                            [ AWAY ]

  Voice "help" (any mode) ──────────────────▶ [ ALARM ]
```

== 2. Trigger logic (sensor fusion)

The truth table combines the reed switch, thermal array, and person detector,
then adds face recognition to separate owner from intruder.

#table(
  columns: (1.2fr, 1.2fr, 1.2fr, 1.6fr, 1.8fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Reed*], [*Heat*], [*Person*], [*Face*], [*Result*],
  [Closed], [—], [—], [—], [Idle],
  [Open], [No], [No], [—], [Log only],
  [Open], [Yes], [No], [—], [Filtered (false alarm)],
  [Open], [Yes], [Yes], [Owner], [Log / stay disarmed],
  [Open], [Yes], [Yes], [Unknown], [Intrusion (alarm)],
)

== 3. Sensors and pinout

#table(
  columns: (1.6fr, 3.4fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Sensor*], [*Connection*],
  [Reed switch], [GPIO 4 (pin 7), normally-open, internal pull-up; door closed = LOW],
  [AMG8833 thermal], [I2C bus 1 (0x69), 8×8 grid; INT on pin 22 / unplugged],
  [OV5647 camera], [CSI, 640×480; IR night-vision filter toggle in dashboard],
  [INMP441 mic], [I2S (`googlevoicehat` overlay), SD on pin 38 / GPIO 20],
  [GSM A7670C], [UART `/dev/serial0` @ 115200, 1.8 V UART (level-shift)],
  [Buzzer], [GPIO 24 (pin 18), active-LOW (drive LOW to sound)],
  [LEDs], [Red 5 / Green 23 / Yellow 27, common cathode → GND],
)

== 4. On-board models (inference only)

#table(
  columns: (1.8fr, 3.2fr),
  stroke: 0.6pt,
  inset: 6pt,
  [*Model*], [*Details*],
  [Person detection], [YOLOv8n exported to NCNN (`yolov8n_ncnn_model`), ~40 MB RAM, 2 threads],
  [Face recognition], [OpenCV LBPH (`face_recognizer.yml` + `face_labels.json`), threshold 75],
  [Face detection], [Haar cascade (`haarcascade_frontalface_default.xml`)],
  [Voice SOS], [Whisper `tiny.en` via faster-whisper (int8), Vosk optional],
)

== 5. Background services

- `rentsecure.service` — the firmware daemon (`run.py`).
- `rentsecure-setup.service` — the setup-mode watcher (`setup_ap.py`), which
  broadcasts the AP + portal when the Pi is not associated to Wi-Fi.

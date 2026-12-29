#set page(paper: "a4", margin: (x: 2cm, y: 2.2cm), numbering: "1 / 1")
#set text(size: 10.5pt)
#set par(justify: true)
#show raw: set text(font: "DejaVu Sans Mono", size: 8pt)

#align(center)[
  #text(size: 17pt, weight: "bold")[RentSecure — Device Firmware & Hardware Guide]
]
#v(1em)

== 1. State Machine

#image("diagrams/state-machine.png", width: 100%)

== 2. Instant Heat-First `DOOR_WATCH` & Consensus Verification

When `AWAY` mode is armed and the debounced reed switch opens (or is already
open when the 30 s `EXIT_DELAY` ends), `firmware.py` begins verification
*immediately at `t = 0 s`* (no 15 s blind wait) via two privacy-preserving
stages:
+ *Stage 1 — Persistent `DOOR_WATCH` (camera stays OFF):* polls AMG8833 at 4 Hz
  using a 6-sample (~1.5 s) sliding window (`>= 2/6` hot samples: `>= 3` pixels
  at `>= ambient + 2.0 °C` and `> 25.0 °C`, or `>= 2` pixels with peak
  `>= ambient + 3.0 °C` and `> 26.5 °C`). Stays active for the entire time the
  door remains open (catching late/hesitant intruders) plus a *12 s post-close
  tail* (catching quick-slip intruders who shut the door immediately). If the
  door closes and stays cold for 12 s, logs non-intrusion silently without
  opening the camera.
+ *Stage 2 — Sharpness-Gated Consensus Vision (only after heat confirmed):*
  pauses Voice SOS to free Pi 4B CPU, opens OV5647, flushes 3 warmup frames,
  and evaluates up to 15 frames (~5.5 s). Applies IR/CLAHE normalization before
  YOLOv8n (`person_conf = 0.26`; single sprint frame `>= 0.55` also confirms a
  person), inspects CLAHE LBPH inside *every* person box's upper 70%
  (`threshold = 60.0`, `std >= 14.0`), and drops motion-blurred face crops
  (Laplacian variance `< 35`). Clearing an owner requires per-identity consensus
  (`>= 3` sharp matches with `0` unknowns and median `<= 56` fast-path; or
  `>= 2` matches with `>= 65%` majority and median `<= 58`; or `1` unmistakable
  match `<= 48` with `0` unknowns) — blocking lucky borderline frames from
  clearing an intruder. Confirmed owners *auto-disarm to `HOME`* and sync via
  `POST /api/device/mode`; unknown/hidden faces trigger an *immediate alarm*.

#table(
  columns: (1.0fr, 1.0fr, 1.1fr, 1.3fr, 2.2fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Reed*], [*Heat*], [*Person*], [*Face*], [*Result*],
  [Closed], [—], [—], [—], [Idle (camera OFF)],
  [Open → Closed], [No (12 s tail)], [Camera OFF], [—], [Non-intrusion: log only, return to AWAY],
  [Open], [Yes (`>=2/6`)], [No], [—], [False alarm filtered: silent, resume `DOOR_WATCH` after 8 s cooldown],
  [Open], [Yes (`>=2/6`)], [Yes], [Owner consensus], [Auto-disarm to `HOME` + sync `POST /api/device/mode`],
  [Open], [Yes (`>=2/6`)], [Yes (or sprint `>=0.55`)], [Unknown / masked / split], [Instant ALARM (`0 s` extra wait): buzzer 60 s + red LED + snapshot + 8 s MP4 + Push + SMS],
)

== 3. IR Camera Color-Profile Handling & Face Dataset Sizing

- *IR vs. visible color shift:* OV5647 night-vision cameras shift between daytime
  RGB, twilight magenta/purple IR-cut leak, and dark IR-LED monochrome.
  `preprocess_for_yolo()` detects low luma (`< 75`), magenta cast
  (`(R+B)/2 - G > 18`), or low saturation (`S < 28`) and feeds CLAHE-normalized
  grayscale-BGR into YOLOv8n, preserving daytime RGB untouched.
- *Neural YuNet + SFace face recognition (replaces LBPH on Pi 4B):* Field
  testing on OV5647 IR frames showed single-class LBPH had `< 2` points of
  separation between enrolled owners (~59) and unregistered strangers (~61).
  RentSecure now uses OpenCV 4.10's built-in *YuNet* (`228 KB` ONNX, 5-point
  facial landmark alignment) + *SFace* (`37 MB` ONNX, 128-D L2-normalized
  embeddings stored in `models/face_embeddings.npz`, cosine threshold `>= 0.42`
  with centroid floor `>= 0.36`, mapped to `dist = (1 - cosine) * 100 <= 58.0`),
  achieving ~50–70 points of separation between owners (`dist 6–35`) and
  strangers (`dist 75–105`) at ~200 ms/frame while remaining gated inside YOLO
  `person` boxes. CLAHE LBPH remains as an automatic fallback if ONNX models
  are absent.
- *Research-backed training count:* Published LBPH benchmarks on Raspberry Pi
  (Ahonen et al., 2006; LRD100/LRD200 Pi studies) identify *30–50 diverse raw
  images per subject* (across 5 head poses and normal/dim lighting) as the
  accuracy-vs-RAM sweet spot—below 10 images accuracy degrades sharply, while
  beyond 100 images yields < 2–3% gain at 2×–4× model bloat. RentSecure captures
  *50 raw frames* (`max_duration = 35 s`) and applies horizontal-flip
  augmentation (*100 samples/person*, capped at 60 raw per person).

== 4. Voice SOS Reliability & Keywords

- Prefers lightweight offline *Vosk* (~60–100 MB RAM) when
  `models/vosk-model-small-en-us-0.15` is present; falls back to *Whisper*
  `tiny.en` (int8, 2 threads, `condition_on_previous_text=False`,
  `no_speech_threshold=0.6`, keyword prompt, and impulse noise rejection).
- *Keywords:* `help me`, `emergency`, `call police`, `intruder`, `please help`,
  and `help` (single-word `help` requires final Vosk utterance confirmation to
  prevent false triggers on words like `"hello"` or `"held"`). Cooldown: 15 s.

== 5. Power & Sensor Wiring (5 V 3 A UPS via GPIO Bus)

The Pi 4B is powered by an external *5 V, 3 A UPS* through a star 5 V/GND power
bus feeding Pi Pins 2 & 4 (`5V`) and Pins 6 & 39 (`GND`) with 20 AWG wire
(recommended: 3 A fuse + 5.6 V TVS diode; *never* plug USB-C simultaneously;
verify 4.95–5.15 V before powering). Full pinout and multimeter checklist are in
`device-firmware/WIRING.md`.

#table(
  columns: (1.5fr, 3.5fr),
  stroke: 0.6pt,
  inset: 5pt,
  [*Component*], [*Connection*],
  [5 V 3 A UPS], [Star 5 V bus (20 AWG) → Pi Pins 2 & 4 (`5V`), Pins 6 & 39 (`GND`); no USB-C; no fuel gauge],
  [A7670C GSM], [Direct from 5 V UPS bus (+ 470–1000 µF & 100 nF caps), common GND; UART `/dev/serial0` @ 115200 (Pins 8/10)],
  [AMG8833 thermal], [I2C bus 1 (`0x69`/`0x68`), SDA Pin 3 / SCL Pin 5; `VIN` via onboard 3.3 V LDO; `INT` Pin 22 or unplugged],
  [OV5647 IR camera], [CSI ribbon (`camera_auto_detect=0`, `dtoverlay=ov5647`), 640×480],
  [Reed switch (NO)], [GPIO 4 (Pin 7) + 10 kΩ pull-up / 1 kΩ series to GND (Pin 25 or GND bus; closed = LOW, open/cut = HIGH)],
  [INMP441 mic], [I2S (`googlevoicehat` overlay), 3.3 V Pin 17, SCK Pin 12, WS Pin 35, SD Pin 38 (`GPIO 20`), L/R GND],
  [Buzzer & LEDs], [Buzzer active-LOW GPIO 24 (Pin 18; `gpio=24=op,dh` in `config.txt`); LEDs Red GPIO 5 (Pin 29), Green GPIO 23 (Pin 16), Yellow GPIO 27 (Pin 13) + 220 Ω, cathode Pin 25 / GND bus],
)

== 6. Services & Diagnostics

- `rentsecure.service` — runs `run.py --with-media --with-gsm` with
  `OMP_NUM_THREADS=2`, `OPENBLAS_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, starting
  `Firmware`, `CloudSync`, `LocalLanServer` (`:8081`), and `BleServer` (BlueZ).
- `rentsecure-setup.service` — runs `setup_ap.py` as fallback Wi-Fi AP when
  unassociated.
- `debug_flow.py` — standalone browser/terminal debugger (`:8085`) showing live
  annotated YOLO/LBPH video, 8×8 thermal heatmap, reed state, and trace logs.

# RentSecure — Final Wiring Guide (authoritative)

This is the single, final reference for how the Raspberry Pi 4 Model B is wired to
every RentSecure component. It corrects the two mistakes in your original wiring list
(marked **🔴 CHANGED**) and documents every pin, color, safety protection, and open
decision.

> **Rule of the Pi 4B:** every GPIO pin is **3.3 V logic and NOT 5 V tolerant**.
> Never feed 5 V into a GPIO. Always double-check with a multimeter before powering.

---

## 1. Component-by-component wiring

### 1.1 AMG8833 thermal array (I2C)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Orange | Pin 2 (5V) | `VIN` | ⚠️ only safe if your breakout has an onboard 3.3V regulator (see §3.1) |
| Brown | Pin 30 (GND) | `GND` | ✅ |
| Blue | Pin 3 (GPIO 2) | `SDA` | ✅ |
| Yellow | Pin 5 (GPIO 3) | `SCL` | ✅ |
| Gray | **Pin 22 (GPIO 25)** | `INT` | 🔴 **CHANGED** — was on Pin 25, which is GND |
| Violet | — (unconnected) | `ADDR` | ✅ floating → I2C address `0x69` |

- **I2C address:** `0x69` (ADDR floating) or `0x68` (ADDR → GND). The test auto-detects both.
- **`INT` may be left unplugged** for the test — we poll over I2C and never use the interrupt.

### 1.2 INMP441 microphone (I2S)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red | Pin 17 (3.3V) | `VDD` | ✅ strictly 3.3 V |
| Brown | Pin 14 (GND) | `GND` | ✅ |
| Yellow | Pin 12 (GPIO 18) | `SCK` (BCLK) | ✅ `PCM_CLK` |
| Green | Pin 35 (GPIO 19) | `WS` (LRCLK) | ✅ `PCM_FS` |
| Blue | **Pin 38 (GPIO 20)** | `SD` (DOUT) | 🔴 **CHANGED** — was on Pin 28 (`ID_SC`) |
| White | Pin 9 (GND) | `L/R` | ✅ tied low → left channel |

- **Pin 28 is `GPIO 1` (`ID_SC`), not I2S.** The I2S data-in (`PCM_DIN`) is **Pin 38 (`GPIO 20`)**.

> ⚠️ **Required software step** — if `arecord -l` / `sd.query_devices()` shows **0 input
> devices**, the I2S sound-card driver isn't loaded (this is a config problem, not wiring).
> Add to `/boot/firmware/config.txt` (Bookworm; `/boot/config.txt` on Bullseye) below the
> last `[all]` line, then `sudo reboot`:
> ```
> dtparam=i2s=on
> dtoverlay=googlevoicehat-soundcard
> ```
> Verify with `arecord -l` — you should now see a `sndrpigooglevoi` card. It runs natively
> at 48 kHz, 2 channels, S32_LE; sounddevice/PyAudio resample it to 16 kHz mono automatically.

### 1.3 Status LEDs (common cathode)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red | Pin 29 (GPIO 5) | Red LED anode | ✅ works (paper Table 4.1 uses GPIO 22/Pin 15) |
| Green | Pin 16 (GPIO 23) | Green LED anode | ✅ |
| Yellow | Pin 13 (GPIO 27) | Yellow LED anode | ✅ |
| — | Pin 6 (GND) | Common cathode | ✅ |

- Each LED needs a **220 Ω** series resistor (usually soldered to the LED leg).
- ⚠️ **Note for the firmware:** the capstone manuscript has two red-LED pins — Fig 3.10 says
  `GPIO 5`/Pin 29, Table 4.1 says `GPIO 22`/Pin 15. Your physical wiring is **GPIO 5**,
  so `config.py` uses GPIO 5. Keep firmware and wiring aligned on this.

### 1.4 Active buzzer (3-pin module, direct)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red | Pin 1 (3.3V) | `VCC` | ⚠️ a 5V-rated buzzer may be silent here (see §3.3) |
| Yellow | Pin 18 (GPIO 24) | `I/O` | ✅ |
| Black | Pin 20 (GND) | `GND` | ✅ |

- Polarity is **unknown until tested** — `test_buzzer.py` determines active-high vs active-low.
- The paper specifies a 5V buzzer switched by a 2N2222 transistor; your 3-pin module is the
  "pre-built" alternative. Both are valid, but the firmware polarity must match (see §3.3).

### 1.5 A7670C 4G LTE GSM module (UART)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red | Pin 4 (5V) | `VCC` | ⚠️ add decoupling caps (see §3.2) |
| Gray | Pin 34 (GND) | `GND` | ✅ |
| Blue | Pin 10 (GPIO 15 = Pi RX) | Module `TXD` | ✅ crossover (module→Pi) |
| Green | Pin 8 (GPIO 14 = Pi TX) | Module `RXD` | ✅ crossover (Pi→module) |
| White | — (unconnected) | — | ✅ |

- **UART crossover:** Pi TX → module RX, Pi RX → module TX. ✅ correct here.
- ⚠️ **Voltage level:** the A7670C silicon is 1.8V. Verify the module `TXD` idle voltage
  with a multimeter before trusting the link (see §3.2).

### 1.6 OV5647 IR camera (CSI)

| Connection | Note |
| :--- | :--- |
| CSI ribbon → CSI port | Metal contacts face the **HDMI ports**; blue stiffener faces USB/Ethernet |
| `/boot/firmware/config.txt` | `camera_auto_detect=0` + `dtoverlay=ov5647` |

---

## 2. Annotated 40-pin header map

Pins your wiring uses are labeled. `( )` = unused.

```
       3V3 [Buzzer VCC]  (1)  (2)  5V [Thermal VIN]
 SDA [Thermal] GPIO2    (3)  (4)  5V [GSM VCC]
 SCL [Thermal] GPIO3    (5)  (6)  GND [LED cathode]
               GPIO4    (7)  (8)  GPIO14 TXD [GSM → module RXD]
 GND [Mic L/R]          (9)  (10) GPIO15 RXD [GSM ← module TXD]
               GPIO17   (11) (12) GPIO18 PCM_CLK [Mic SCK]
               GPIO27   (13) (14) GND [Mic GND]
               GPIO22   (15) (16) GPIO23 [LED Green]
 3V3 [Mic VDD]          (17) (18) GPIO24 [Buzzer I/O]
               GPIO10   (19) (20) GND [Buzzer GND]
               GPIO9    (21) (22) GPIO25 [Thermal INT]  ← CHANGED from Pin 25
               GPIO11   (23) (24) GPIO8  ( )
 GND [was thermal INT]  (25) (26) GPIO7  ( )
               GPIO0    (27) (28) GPIO1  ( )  ← was Mic SD (WRONG)
               GPIO5    (29) (30) GND [Thermal GND]
               GPIO6    (31) (32) GPIO12 ( )
               GPIO13   (33) (34) GND [GSM GND]
 GPIO19 PCM_FS [Mic WS] (35) (36) GPIO16 ( )
               GPIO26   (37) (38) GPIO20 PCM_DIN [Mic SD]  ← CHANGED from Pin 28
 GND                    (39) (40) GPIO21 PCM_DOUT ( )
```

---

## 3. Safety notes & open decisions

### 3.1 Thermal `VIN` (5 V vs 3.3 V)
The bare AMG8833 chip is **3.3 V max**. Your orange wire supplies **5 V**:
- **Safe** if your breakout has an onboard 3.3 V LDO (most `GY-AMG8833`/Adafruit boards do).
- **Dangerous** if it's a bare 3.3 V-only board with no regulator.
- **Check:** after powering the sensor alone (SDA/SCL disconnected from the Pi), measure
  `SDA→GND` and `SCL→GND`. Both must read **~3.3 V**, not 5 V.

### 3.2 GSM UART level & LTE current bursts
- **TXD voltage check:** power the module alone, measure `Module TXD → GND`:
  - **~3.3 V** → safe direct.
  - **~5 V** → add a `1 kΩ + 2 kΩ` divider on `Module TXD → Pi Pin 10` (5V → 3.33V).
  - **~1.8 V** → use a 1.8V↔3.3V level shifter (or tie the board's `VIO` pin to Pi 3.3V).
- **Decoupling:** solder a **470–1000 µF** electrolytic + **100 nF** ceramic cap across the
  module `VCC`/`GND` (mind polarity) and use short 20–22 AWG power wires. LTE TX bursts draw
  **1.5–2 A** and can brown-out the Pi without this.
- **Serial console:** `sudo raspi-config nonint do_serial_hw 0` + `do_serial_cons 1`, then reboot.

### 3.3 Buzzer polarity & voltage
- Your module is wired **directly** (no 2N2222), so `test_buzzer.py` detects polarity.
- If it stays **silent** on both polarities, it's likely a 5V buzzer under-driven at 3.3V —
  move `VCC` to **Pin 2 (5V)**.
- **If you later switch to the paper's bare 5V buzzer + 2N2222 circuit** (active-high):
  ```
  Pi 5V (Pin 2) ──► Buzzer (+)
                    Buzzer (-) ──► 2N2222 Collector
  Pi GPIO24 (Pin 18) ──[1 kΩ]──► 2N2222 Base ──[10 kΩ]──► GND
  Pi GND (Pin 20) ◄──────────── 2N2222 Emitter
  ```
  (Optional 1N4148 flyback diode across the buzzer if it's coil-based.)

### 3.4 Reed switch — use the NORMALLY OPEN (NO) one
Use the **NO** reed switch (the one that closes/conducts when the magnet is near).
Mount the magnet on the door and the reed on the frame:
```
Pi 3.3V (Pin 1) ──[10 kΩ]──┬──[1 kΩ]──► GPIO 4 (Pin 7)
                           │
                   [NO Reed Switch] ──► GND (Pin 39)
```
- Door CLOSED (magnet near) → reed closed → GPIO 4 = LOW (secure).
- Door OPEN (magnet away) → reed open → GPIO 4 = HIGH (alarm).
- Wire cut → circuit open → HIGH (fail-safe!).

> The paper calls this "normally closed", but that means the *loop* is closed when
> the door is closed/secure — physically that requires the **NO** reed switch. If you
> wire the NC ("closed") one instead, the logic inverts and you lose fail-safe. Test
> with `test_reed_switch.py`.

---

## 4. Power & protection summary

| Concern | Protection |
| :--- | :--- |
| Pi GPIO is 3.3 V only | Verify every data pin reads ≤3.3 V before connecting |
| GSM LTE TX bursts (1.5–2 A) | 470–1000 µF + 100 nF across `VCC`/`GND` |
| AMG8833 5 V `VIN` | Confirm onboard LDO / measure SDA-SCL at 3.3 V |
| Buzzer GPIO current | 3-pin module has onboard resistor; bare transistor needs 1 kΩ base resistor |
| LED current | 220 Ω per LED |
| Reed switch short / EMI | 10 kΩ pull-up + 1 kΩ series, debounce |

---

## 5. Pre-power multimeter checklist

1. **Shorts:** resistance between `5V` and `GND`, and `3.3V` and `GND` — neither near 0 Ω.
2. **Thermal INT** on Pin 22 (or unplugged), **not** Pin 25.
3. **Mic SD** on Pin 38 (GPIO 20), **not** Pin 28.
4. **AMG8833 I2C** idle voltage = ~3.3 V (not 5 V).
5. **GSM TXD** idle voltage = ~3.3 V (add divider/shifter if 5 V or 1.8 V).
6. **5 V rail** under load stays ≥ 4.75 V (`vcgencmd get_throttled` = `0x0`).

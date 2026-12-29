# RentSecure — Final Wiring Guide (5 V 3 A UPS via GPIO Power Bus)

This is the authoritative hardware wiring reference for the Raspberry Pi 4 Model B
(2 GB) powered by an external **5 V, 3 A UPS** through the GPIO 5 V power pins
(instead of the USB-C port).

> **CRITICAL SAFETY RULES (GPIO 5 V Powering):**
> 1. **Every GPIO data pin is 3.3 V logic and NOT 5 V tolerant.** Never feed 5 V into any GPIO data pin.
> 2. **Powering via GPIO 5 V bypasses USB-C protection.** Verify UPS output reads **4.95 V – 5.15 V (strictly ≤ 5.25 V)** with a multimeter *before* connecting to the Pi.
> 3. **NEVER plug a USB-C power adapter into the Pi while the GPIO 5 V UPS is connected** — back-feeding can damage the Pi or the UPS.
> 4. **Use a star/bus 5 V distribution rail (18–20 AWG)** from the UPS output so GSM 1.5–2 A LTE bursts draw straight from the UPS, NOT through thin jumpers chained through the Pi header.

---

## 1. Migration from Previous USB-C Wiring (What Moves & What Stays!)

If your sensors were previously plugged directly into the Pi header while
powered via USB-C, **every GPIO signal/data pin stays on the exact same pin**.
Only **4 power/ground wires** move off Pins 2, 4, 6, and 39 so the 5 V 3 A UPS
can safely feed those pins:

| Pi Pin | Previously Connected | Now Connected To | Where the Old Sensor Wire Moves |
| :--- | :--- | :--- | :--- |
| **Pin 2 (5V)** | AMG8833 Thermal `VIN` (Orange) | **UPS `5V (+)` Bus** | Move AMG8833 `VIN` to the **UPS 5 V Bus** *(only if onboard 3.3 V LDO verified; otherwise Pin 1/17 3.3 V)* |
| **Pin 4 (5V)** | A7670C GSM `VCC` (Red) | **UPS `5V (+)` Bus** | Move A7670C `VCC` directly to the **UPS 5 V Bus** (+ 470–1000 µF & 100 nF caps) — eliminates LTE brownouts! |
| **Pin 6 (GND)** | Status LEDs Common Cathode | **UPS `GND (-)` Bus** | Move LED Common Cathode to **Pin 25 (GND)** *(free)* or the **UPS GND Bus** |
| **Pin 39 (GND)** | Reed Switch GND | **UPS `GND (-)` Bus** | Move Reed Switch GND to **Pin 25 (GND)** or the **UPS GND Bus** |

> **Unchanged pins (leave as-is):** Thermal `SDA` (Pin 3), `SCL` (Pin 5), `GND` (Pin 30), `INT` (Pin 22/unplugged); Mic `VDD` (Pin 17), `GND` (Pin 14), `SCK` (Pin 12), `WS` (Pin 35), `SD` (Pin 38), `L/R` (Pin 9); LEDs Red (Pin 29), Green (Pin 16), Yellow (Pin 13); Buzzer `VCC` (Pin 1), `I/O` (Pin 18), `GND` (Pin 20); GSM `TXD` (Pin 10), `RXD` (Pin 8), `GND` (Pin 34); Reed signal (Pin 7 + 10 kΩ to Pin 1); Camera CSI ribbon.

---

## 2. Power Distribution (5 V 3 A UPS → Star Power Bus)

Wire the UPS `5V OUT (+)` and `GND (-)` to a small terminal block / perfboard
power bus (recommended: **3 A inline fuse or PTC polyfuse** + optional **5.6 V
SMBJ5.0A TVS diode** across 5 V and GND):

```
                      ┌──[20 AWG]──► Pi Pin 2 & Pin 4 (5 V IN)
5 V 3 A UPS (+) ──[3A Fuse]──┼──[20 AWG]──► A7670C GSM VCC (+ 470–1000 µF & 100 nF caps)
                      └──[22 AWG]──► AMG8833 VIN (only if breakout has onboard 3.3 V LDO)

                      ┌──[20 AWG]──► Pi Pin 6 & Pin 39 (GND)
5 V 3 A UPS (-) ──────┼──[20 AWG]──► A7670C GSM GND (common ground)
                      └──[22 AWG]──► Shared GND rail (AMG8833, LEDs, Buzzer, Reed, Mic)
```

- Connecting **both Pin 2 and Pin 4** in parallel (and **Pin 6 + Pin 39** for GND) splits current across two header contacts, reducing voltage drop under YOLO + IR LED load.
- The UPS operates transparently without an I2C fuel-gauge chip, so battery percentage is not reported in software.

---

## 3. Component-by-Component Wiring

### 2.1 5 V 3 A UPS (GPIO Power Input — replaces USB-C)

| Wire | Connection | Note |
| :--- | :--- | :--- |
| Red (20 AWG) | UPS `5V OUT (+)` → 5 V Bus → **Pin 2 & Pin 4 (5V)** | Regulated 5.0–5.15 V max; **unplug USB-C** |
| Black (20 AWG) | UPS `GND (-)` → GND Bus → **Pin 6 & Pin 39 (GND)** | Common ground with all modules |

### 2.2 AMG8833 Thermal Array (I2C)

| Wire color | Connection | Signal | Note |
| :--- | :--- | :--- | :--- |
| Orange | **5 V Bus** (or Pin 1 3.3V if 3.3V breakout) | `VIN` | ⚠️ Verify onboard 3.3 V LDO before feeding 5 V (§4.1) |
| Brown | Pin 30 (GND) / GND Bus | `GND` | ✅ |
| Blue | Pin 3 (GPIO 2) | `SDA` | ✅ |
| Yellow | Pin 5 (GPIO 3) | `SCL` | ✅ |
| Gray | **Pin 22 (GPIO 25)** *(or unplugged)* | `INT` | ✅ Never connect to Pin 25 (GND) |
| Violet | Unconnected (or GND for `0x68`) | `ADDR` | Auto-detected (`0x69` / `0x68`) |

### 2.3 INMP441 Microphone (I2S)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red | Pin 17 (3.3V) | `VDD` | ✅ Strictly 3.3 V |
| Brown | Pin 14 (GND) | `GND` | ✅ |
| Yellow | Pin 12 (GPIO 18) | `SCK` (BCLK) | ✅ `PCM_CLK` |
| Green | Pin 35 (GPIO 19) | `WS` (LRCLK) | ✅ `PCM_FS` |
| Blue | **Pin 38 (GPIO 20)** | `SD` (DOUT) | ✅ `PCM_DIN` (not Pin 28) |
| White | Pin 9 (GND) | `L/R` | ✅ Tied low = left channel |

> Required `/boot/firmware/config.txt` overlay: `dtparam=i2s=on` and `dtoverlay=googlevoicehat-soundcard`.

### 2.4 Status LEDs (Common Cathode, 220 Ω Resistors)

| Wire color | Raspberry Pi pin | Signal | Meaning |
| :--- | :--- | :--- | :--- |
| Red | Pin 29 (GPIO 5) | Red LED anode | Blinking = Alarm, Steady = Fault |
| Green | Pin 16 (GPIO 23) | Green LED anode | Steady = Home (Standby / Disarmed) |
| Yellow | Pin 13 (GPIO 27) | Yellow LED anode | Steady = Away (Armed), Blinking = Exit Delay |
| Common | **Pin 25 (GND)** or GND Bus | Common cathode | ✅ Moved off Pin 6 so UPS GND uses Pin 6 |

### 2.5 Active Buzzer (3-pin Module)

| Wire color | Raspberry Pi pin | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red | Pin 1 (3.3V) *(or 5 V Bus if 5V-only)* | `VCC` | Verify loudness with `test_buzzer.py` |
| Yellow | Pin 18 (GPIO 24) | `I/O` | Active-LOW in `config.py`; add `gpio=24=op,dh` in `/boot/firmware/config.txt` to prevent brief buzz during boot/restart |
| Black | Pin 20 (GND) | `GND` | ✅ |

### 2.6 A7670C 4G LTE GSM Module (UART)

| Wire color | Connection | Signal | Note |
| :--- | :--- | :--- | :--- |
| Red (20 AWG) | **5 V UPS Bus** *(direct, not via Pi)* | `VCC` | Add **470–1000 µF + 100 nF** across `VCC`/`GND` |
| Gray (20 AWG) | **GND Bus** + Pin 34 (GND) | `GND` | Common ground |
| Blue | Pin 10 (GPIO 15 = Pi RX) | Module `TXD` | ⚠️ Check idle voltage ≤ 3.3 V (§4.2) |
| Green | Pin 8 (GPIO 14 = Pi TX) | Module `RXD` | ✅ Crossover |

### 2.7 Magnetic Reed Switch (Normally Open — Fail-Safe Closed Loop)

```
Pi 3.3V (Pin 1) ──[10 kΩ]──┬──[1 kΩ]──► GPIO 4 (Pin 7)
                           │
                   [NO Reed Switch] ──► GND (Pin 25 or GND Bus)
```

- Door CLOSED (magnet near) → reed closed → `GPIO 4 = LOW` (secure).
- Door OPEN (magnet away) or wire cut → `GPIO 4 = HIGH` (open / trigger).

### 2.8 OV5647 IR-Cut Camera (CSI)

- CSI ribbon contacts face HDMI ports; blue stiffener faces USB/Ethernet.
- `/boot/firmware/config.txt`: `camera_auto_detect=0` + `dtoverlay=ov5647`.

---

## 4. Annotated 40-Pin Header Map (UPS GPIO Powered)

```
       3V3 [Buzzer/Reed] (1)  (2)  5V IN [UPS 5V Bus (+)]
 SDA [Thermal] GPIO2     (3)  (4)  5V IN [UPS 5V Bus (+)]
 SCL [Thermal] GPIO3     (5)  (6)  GND   [UPS GND Bus (-)]
 [Reed Switch] GPIO4     (7)  (8)  GPIO14 TXD [GSM → module RXD]
 GND [Mic L/R]           (9)  (10) GPIO15 RXD [GSM ← module TXD]
               GPIO17   (11)  (12) GPIO18 PCM_CLK [Mic SCK]
 [LED Yellow]  GPIO27   (13)  (14) GND [Mic GND]
               GPIO22   (15)  (16) GPIO23 [LED Green]
 3V3 [Mic VDD]          (17)  (18) GPIO24 [Buzzer I/O]
               GPIO10   (19)  (20) GND [Buzzer GND]
               GPIO9    (21)  (22) GPIO25 [Thermal INT (optional)]
               GPIO11   (23)  (24) GPIO8  ( )
 GND [LEDs / Reed GND]  (25)  (26) GPIO7  ( )
               GPIO0    (27)  (28) GPIO1  ( )
 [LED Red]     GPIO5    (29)  (30) GND [Thermal GND]
               GPIO6    (31)  (32) GPIO12 ( )
               GPIO13   (33)  (34) GND [GSM GND]
 GPIO19 PCM_FS [Mic WS] (35)  (36) GPIO16 ( )
               GPIO26   (37)  (38) GPIO20 PCM_DIN [Mic SD]
 GND [UPS GND Bus (-)]  (39)  (40) GPIO21 ( )
```

---

## 5. Safety Notes & Pre-Power Multimeter Checklist

### 4.1 Thermal `VIN` (5 V vs 3.3 V)
- Power the AMG8833 breakout alone first; measure `SDA→GND` and `SCL→GND`. Both must read **~3.3 V**, never 5 V.

### 4.2 GSM UART Level & LTE Current Bursts
- Measure `Module TXD → GND` idle voltage: ~3.3 V is safe direct; 5 V requires a `1 kΩ / 2 kΩ` divider; 1.8 V requires a 1.8 V ↔ 3.3 V level shifter (or tying `VIO` to 3.3 V).
- Disable serial console: `sudo raspi-config nonint do_serial_hw 0 && sudo raspi-config nonint do_serial_cons 1`.

### 4.3 Pre-Power Multimeter Checklist (Mandatory with GPIO 5 V UPS!)
1. **USB-C unplugged:** Confirm nothing is plugged into the Pi USB-C power port.
2. **UPS output voltage:** Measure UPS `5V OUT` unloaded and with dummy load — must be **4.95 V – 5.15 V** (never > 5.25 V).
3. **Polarity:** Double-check Red (+) → Pin 2/4 and Black (-) → Pin 6/39 (reversed GPIO power destroys the Pi instantly).
4. **No shorts:** Continuity check between 5 V bus and GND, and 3.3 V and GND — neither near 0 Ω.
5. **Under-load stability:** After boot, run `vcgencmd get_throttled` during camera + YOLO + SMS test — must remain `throttled=0x0`.

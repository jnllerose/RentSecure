#!/usr/bin/env python3
"""
test_buzzer.py — active buzzer test (and polarity detection)
============================================================

What this proves:
  * The buzzer module sounds and we learn whether it is ACTIVE-HIGH or ACTIVE-LOW.

Why polarity matters:
  * A 3-pin buzzer module (VCC / I-O / GND) has an onboard transistor. Two common
    designs exist:
      - S8050 NPN  -> sounds when I-O is HIGH (active-high)
      - S8550 PNP  -> sounds when I-O is LOW  (active-low)
  * The capstone paper specifies an active-HIGH buzzer switched by a 2N2222, but
    your module is wired directly to 3.3V/GND/GPIO24, so this test finds the
    truth empirically instead of guessing.

Run:
  python3 test_buzzer.py
"""

import sys
import time

from config import BUZZER


def main():
    try:
        from gpiozero import DigitalOutputDevice
    except ImportError:
        sys.exit("gpiozero not installed. Run: sudo apt install python3-gpiozero")

    pin = BUZZER["gpio"]
    configured_ah = BUZZER.get("active_high", False)
    buz = DigitalOutputDevice(pin, active_high=True)  # raw probe: .on() => 3.3V, .off() => 0V

    print("Buzzer polarity test on GPIO %d (config.py active_high=%s). Listen to the board.\n"
          % (pin, configured_ah))

    silence = buz.off
    try:
        print("  Step 1: driving GPIO HIGH for 2 seconds ...")
        buz.on()
        time.sleep(2)
        buz.off()
        time.sleep(0.5)
        high_sounds = input("  Did the buzzer sound during those 2s? (y/n): ").strip().lower() == "y"

        print("\n  Step 2: driving GPIO LOW for 2 seconds ...")
        buz.off()
        time.sleep(2)
        low_sounds = input("  Did the buzzer sound during those 2s? (y/n): ").strip().lower() == "y"

        if high_sounds and not low_sounds:
            mode = "ACTIVE-HIGH"
        elif low_sounds and not high_sounds:
            mode = "ACTIVE-LOW"
        elif high_sounds and low_sounds:
            mode = "AMBIGUOUS (sounds in both states)"
        else:
            mode = "SILENT (no sound in either state)"

        print("\nResult: %s" % mode)
        if mode == "ACTIVE-HIGH":
            sound, silence = buz.on, buz.off
            print("  Matches the paper's expected polarity. Firmware sets GPIO HIGH to sound.")
        elif mode == "ACTIVE-LOW":
            sound, silence = buz.off, buz.on
            print("  Your module is active-LOW. Firmware must set GPIO LOW to sound (invert logic).")
        else:
            silence = buz.off
            if mode.startswith("AMBIGUOUS"):
                print("  Check VCC is on 3.3V and GND is on pin 20, then re-run.")
            else:
                print("  No sound. Likely causes:")
                print("    * 5V-rated buzzer under-driven at 3.3V -> try VCC on 5V (pin 2).")
                print("    * Wrong GPIO or bad GND -> verify pin 18 (GPIO 24) and pin 20 (GND).")

        if mode in ("ACTIVE-HIGH", "ACTIVE-LOW"):
            print("\nDemo: 3 short beeps using the detected polarity.")
            for _ in range(3):
                sound()
                time.sleep(0.2)
                silence()
                time.sleep(0.2)
    finally:
        try:
            silence()
            buz.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()

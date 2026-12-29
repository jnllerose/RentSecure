#!/usr/bin/env python3
"""
test_leds.py — Red / Green / Yellow status LED test
====================================================

What this proves:
  * Each LED lights on its own GPIO and the common-cathode GND is shared.

What you learn:
  * Common cathode: all three cathodes share one GND pin; each anode is a GPIO.
  * Setting a GPIO HIGH (3.3V) forward-biases the LED through its 220-ohm
    resistor; LOW (0V) turns it off. That is "active-high" driving.
  * In the real system: steady GREEN = Home / Standby, steady YELLOW = Away/armed,
    blinking YELLOW = exit delay countdown, blinking RED = alarm, steady RED = fault.

Run:
  python3 test_leds.py
"""

import sys
import time

from config import LEDS


def main():
    try:
        from gpiozero import LED
    except ImportError:
        sys.exit("gpiozero not installed. Run: sudo apt install python3-gpiozero")

    leds = {}
    for name, pin in LEDS.items():
        leds[name] = LED(pin)   # active-high by default, BCM numbering
        print("Created %-6s LED on GPIO %d" % (name.upper(), pin))

    order = ["red", "green", "yellow"]
    try:
        print("\nEach LED blinks 3 times, one at a time. Watch the board.")
        for name in order:
            led = leds[name]
            for _ in range(3):
                led.on()
                time.sleep(0.3)
                led.off()
                time.sleep(0.3)
            print("  %s blinked 3x" % name.upper())

        print("\nNow all three turn on together for 3s (steady), then off.")
        for led in leds.values():
            led.on()
        time.sleep(3)
    finally:
        for led in leds.values():
            try:
                led.off()
                led.close()
            except Exception:
                pass

    print("Done. If any LED did not light, check its anode pin and the shared GND (pin 6).")


if __name__ == "__main__":
    main()

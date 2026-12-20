#!/usr/bin/env python3
"""
test_reed_switch.py — magnetic reed switch (door open/close) test
=================================================================

Which switch to use: the NORMALLY OPEN (NO) one — the one that CLOSES (conducts)
when the magnet is near. Mount the magnet on the door and the reed on the frame:

    door CLOSED (magnet near) -> reed closed -> GPIO 4 LOW    (secure)
    door OPEN   (magnet away)  -> reed open   -> GPIO 4 HIGH   (alarm)
    wire cut                   -> circuit open -> HIGH           (fail-safe!)

(Despite the paper's wording "normally closed", the fail-safe behaviour it
describes is the NO reed switch — the *loop* is closed when the door is closed.)

Wiring:
    One reed wire   -> GPIO 4 (physical pin 7)
    Other reed wire -> GND (physical pin 39 or 6)
    Recommended: 10 kOhm pull-up from GPIO 4 to 3.3V (pin 1/17), and a 1 kOhm
    series resistor in line for short-circuit protection.

Behaviour: prints the live door state and buzzes the buzzer for ~1 s each time
the door OPENS. Ctrl+C to quit.

Run:
    python test_reed_switch.py
    python test_reed_switch.py --normally-closed   # if you wired an NC reed
"""

import argparse
import time

from config import REED, BUZZER


def main():
    ap = argparse.ArgumentParser(description="Reed switch door test")
    ap.add_argument("--normally-closed", action="store_true",
                    help="use a normally-closed reed instead of normally-open")
    args = ap.parse_args()

    from gpiozero import Button, LED

    normally_open = REED.get("normally_open", True)
    if args.normally_closed:
        normally_open = False

    # Button with internal pull-up: LOW (is_pressed) = circuit closed to GND.
    reed = Button(REED["gpio"], pull_up=True, bounce_time=0.05)
    buzzer = LED(BUZZER["gpio"], active_high=BUZZER.get("active_high", True))

    # NO reed: magnet near (door closed) = closed circuit = LOW = is_pressed True,
    #          so door_open = NOT is_pressed. NC reed is the inverse.
    door_open = (lambda: reed.is_pressed) if not normally_open else (lambda: not reed.is_pressed)

    print("Watching reed switch on GPIO %d (%s). Ctrl+C to quit." % (
        REED["gpio"], "normally-open" if normally_open else "normally-closed"))
    print("Door state:", "OPEN" if door_open() else "CLOSED")

    last = None
    try:
        while True:
            state = door_open()
            if state != last:
                print("DOOR %s  %s" % ("OPENED" if state else "CLOSED", time.strftime("%H:%M:%S")))
                last = state
                if state:               # buzz when the door opens
                    buzzer.on()
                    time.sleep(1.0)
                    buzzer.off()
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        buzzer.off()
        print("\nDone.")


if __name__ == "__main__":
    main()

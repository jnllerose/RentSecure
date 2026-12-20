#!/usr/bin/env python3
"""
sensor_test.py — menu to run each RentSecure sensor test
========================================================

Usage:
  python3 sensor_test.py            # interactive menu
  python3 sensor_test.py thermal    # run one test directly

Run from this folder so the config and test modules are found.
"""

from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent

TESTS = {
    "thermal": ("test_thermal.py",     "AMG8833 8x8 thermal array (I2C)"),
    "mic":     ("test_mic.py",         "INMP441 I2S microphone (level test)"),
    "voice":   ("voice_trigger.py",    "Voice wake-word 'help' (Vosk/Whisper)"),
    "leds":    ("test_leds.py",        "Red / Green / Yellow status LEDs"),
    "buzzer":  ("test_buzzer.py",      "Active buzzer (+ polarity detection)"),
    "reed":    ("test_reed_switch.py", "Magnetic reed switch (door open/close)"),
    "gsm":     ("test_gsm.py",         "A7670C GSM module (AT commands)"),
    "camera":  ("test_camera.py",      "OV5647 IR camera live stream"),
    "person":  ("test_person_detection.py", "YOLO person detection (bounding boxes)"),
    "capture": ("capture_training.py", "Capture owner face images (recognition)"),
    "web":     ("web_viewer.py",       "Web dashboard (all sensors in browser)"),
}


def run(name):
    script = HERE / TESTS[name][0]
    print("\n=== Running: %s ===\n" % name)
    subprocess.run([sys.executable, str(script)], cwd=str(HERE))


def main():
    if len(sys.argv) > 1:
        name = sys.argv[1].strip().lower()
        if name not in TESTS:
            sys.exit("Unknown test '%s'. Valid options: %s" % (name, ", ".join(TESTS)))
        run(name)
        return

    while True:
        print("RentSecure sensor tests — pick one:\n")
        keys = list(TESTS)
        for i, k in enumerate(keys, 1):
            print("  %d. %-8s %s" % (i, k, TESTS[k][1]))
        print("  q. quit\n")
        choice = input("> ").strip().lower()
        if choice == "q":
            break
        if choice.isdigit() and 1 <= int(choice) <= len(keys):
            run(keys[int(choice) - 1])
        else:
            print("Invalid choice.\n")


if __name__ == "__main__":
    main()

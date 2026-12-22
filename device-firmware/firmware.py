#!/usr/bin/env python3
"""
firmware.py — RentSecure device firmware (multi-sensor state machine daemon)
===========================================================================

The always-on controller that ties the sensors together using the verified
trigger logic from the capstone paper (thermal AND YOLO fusion, then face):

    HOME ──arm()──► EXIT_DELAY (30s) ──► AWAY (armed)
    AWAY ──door open──► ENTRY_DELAY (15s) ──► VERIFYING (8s)
       └──disarm()────────────────────────────► HOME

    VERIFYING → thermal + YOLO person?
        ├─ no  → non-intrusion: log, stay silent, back to AWAY
        └─ yes → face recognized as owner?  → owner: log, back to AWAY
                 └─ unregistered / no face  → ALARM (60s): buzzer + red LED
                                              + snapshot/video + SMS (hook)

Voice SOS ("help") is active in both HOME and AWAY (30 s cooldown).

TODO hooks (later Phase 4 steps): backend heartbeat/events, GSM SMS
escalation, on-device SQLite offline queue, snapshot/video capture.
"""

import threading
import time
from enum import Enum

import numpy as np

from config import BUZZER, CAMERA, LEDS, MODELS, REED, THERMAL, VOICE


class State(Enum):
    HOME = "home"
    EXIT_DELAY = "exit_delay"
    AWAY = "away"
    ENTRY_DELAY = "entry_delay"
    VERIFYING = "verifying"
    ALARM = "alarm"


class Firmware:
    """RentSecure state machine with sensor fusion."""

    def __init__(
        self,
        exit_delay: float = 30.0,
        entry_delay: float = 15.0,
        verify_window: float = 8.0,
        alarm_duration: float = 60.0,
    ):
        self.exit_delay = exit_delay
        self.entry_delay = entry_delay
        self.verify_window = verify_window
        self.alarm_duration = alarm_duration

        self.state = State.HOME
        self._stop = threading.Event()

        self.reed = None
        self.buzzer = None
        self.leds: dict[str, object] = {}
        self.thermal_bus = None
        self.thermal_addr = None
        self.person = None
        self.face = None
        self.voice = None

        self._on_alarm = None      # callback hook: on_alarm(state_dict)
        self._on_event = None      # callback hook: on_event(event_type, details)

        self._init_gpio()
        self._init_thermal()
        self._init_vision()
        self._init_voice()

    # ------------------------------------------------------------------ setup
    def _init_gpio(self) -> None:
        try:
            from gpiozero import Button, LED
            self.reed = Button(REED["gpio"], pull_up=True, bounce_time=0.05)
            self.buzzer = LED(BUZZER["gpio"], active_high=BUZZER.get("active_high", False))
            self.leds = {name: LED(pin) for name, pin in LEDS.items()}
        except Exception as e:
            print("[firmware] GPIO init failed:", e)

    def _init_thermal(self) -> None:
        try:
            from test_thermal import _get_bus, find_sensor
            self.thermal_bus = _get_bus(THERMAL["i2c_bus"])
            self.thermal_addr = find_sensor(self.thermal_bus, THERMAL["addresses"])
            print("[firmware] thermal: 0x%02X" % self.thermal_addr if self.thermal_addr else "[firmware] thermal: not found")
        except Exception as e:
            print("[firmware] thermal init failed:", e)

    def _init_vision(self) -> None:
        try:
            from models import PersonDetector
            self.person = PersonDetector(MODELS["person_detector"], conf=MODELS.get("person_conf", 0.40))
            print("[firmware] person detector:", getattr(self.person, "backend", "?"))
        except Exception as e:
            print("[firmware] person detector init failed:", e)

        try:
            from pathlib import Path
            if Path(MODELS["face_recognizer"]).exists():
                from models import load_face_recognizer
                self.face = load_face_recognizer()
                print("[firmware] face recognizer loaded")
        except Exception as e:
            print("[firmware] face recognizer init failed:", e)

    def _init_voice(self) -> None:
        try:
            if VOICE["engine"] == "vosk":
                from voice_trigger import VoskTrigger
                self.voice = VoskTrigger(
                    VOICE["vosk_model"], VOICE["phrases"],
                    sample_rate=VOICE["sample_rate"], cooldown=VOICE["cooldown_sec"],
                )
            else:
                from voice_trigger import WhisperTrigger
                self.voice = WhisperTrigger(
                    model_size=VOICE["whisper_model"], sample_rate=VOICE["sample_rate"],
                    phrases=VOICE["phrases"], cooldown=VOICE["cooldown_sec"],
                    rms_gate=VOICE.get("whisper_rms_gate", 180), cpu_threads=2,
                )
            print("[firmware] voice:", VOICE["engine"])
        except Exception as e:
            print("[firmware] voice init failed:", e)

    # -------------------------------------------------------------- door state
    def _door_open(self) -> bool:
        if self.reed is None:
            return False
        normally_open = REED.get("normally_open", True)
        return (not self.reed.is_pressed) if normally_open else self.reed.is_pressed

    # ------------------------------------------------------------------ arming
    def arm(self) -> None:
        if self.state == State.HOME:
            self.state = State.EXIT_DELAY
            self._log("arming (exit delay)")
            threading.Thread(target=self._run_exit_delay, daemon=True).start()

    def disarm(self) -> None:
        if self.state in (State.AWAY, State.ENTRY_DELAY, State.EXIT_DELAY, State.ALARM):
            self.state = State.HOME
            self._silence_alarm()
            self._set_led("green", False)
            self._set_led("red", False)
            self._set_led("yellow", True)  # Home = steady yellow
            self._log("disarmed (HOME)")

    def _run_exit_delay(self) -> None:
        deadline = time.monotonic() + self.exit_delay
        while time.monotonic() < deadline and self.state == State.EXIT_DELAY:
            self._toggle_led("yellow")
            time.sleep(0.5)
        if self.state == State.EXIT_DELAY:
            self.state = State.AWAY
            self._set_led("yellow", False)
            self._set_led("green", True)   # Away = steady green
            self._log("armed (AWAY)")

    # -------------------------------------------------------------- main loop
    def run(self) -> None:
        if self.voice is not None:
            threading.Thread(target=self._voice_loop, daemon=True).start()

        self._set_led("yellow", True)  # Home on boot
        self._log("running (HOME)")
        last_door = self._door_open()
        while not self._stop.is_set():
            door = self._door_open()
            if door != last_door:
                last_door = door
                if door:
                    self._on_door_open()
            time.sleep(0.05)

    def _on_door_open(self) -> None:
        self._emit_event("door", "opened")
        if self.state == State.AWAY:
            self.state = State.ENTRY_DELAY
            self._log("door opened while armed (entry delay)")
            threading.Thread(target=self._run_entry_delay, daemon=True).start()

    def _run_entry_delay(self) -> None:
        deadline = time.monotonic() + self.entry_delay
        while time.monotonic() < deadline and self.state == State.ENTRY_DELAY:
            self._toggle_led("yellow")
            time.sleep(0.2)
        if self.state == State.ENTRY_DELAY:
            self._run_verification()

    def _run_verification(self) -> None:
        self.state = State.VERIFYING
        self._set_led("yellow", False)
        self._log("verifying (thermal + YOLO)…")

        person, owner, face_name, frame = self._verify()
        if not person:
            self._emit_event("non_intrusion", "no human verified")
            self._log("non-intrusion: no human verified")
            self._to_away()
            return
        if owner:
            self._emit_event("owner", face_name)
            self._log("owner detected (%s): no alarm" % face_name)
            self._to_away()
            return
        # Unregistered person → intrusion
        self._trigger_alarm(frame)

    def _to_away(self) -> None:
        self.state = State.AWAY
        self._set_led("green", True)

    # ------------------------------------------------------------ verification
    def _verify(self):
        """Thermal AND YOLO fusion, then face. Returns (person, owner, name, frame)."""
        thermal_ok = self._thermal_verify(self.verify_window)
        person, owner, name, frame = self._camera_check()
        return (thermal_ok and person), owner, name, frame

    def _thermal_verify(self, window_sec: float) -> bool:
        if self.thermal_bus is None or self.thermal_addr is None:
            return True  # no sensor → don't block on thermal
        from test_thermal import read_pixels
        deadline = time.monotonic() + window_sec
        streak = 0
        last = 0.0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now - last >= 0.5:  # ~2 Hz
                last = now
                pixels = read_pixels(self.thermal_bus, self.thermal_addr)
                ambient = float(np.median(pixels))
                hot = sum(
                    1 for t in pixels
                    if t >= ambient + THERMAL["hot_delta_c"] and t > THERMAL["hot_min_c"]
                )
                if hot >= THERMAL["hot_min_pixels"]:
                    streak += 1
                    if streak >= 2:
                        return True
                else:
                    streak = 0
        return False

    def _camera_check(self):
        """Capture a few frames, run YOLO + face. Returns (person, owner, name, frame)."""
        if self.person is None:
            return True, False, None, None  # no AI → treat as person (thermal decides)
        try:
            import cv2
            from picamera2 import Picamera2
            picam2 = Picamera2()
            picam2.configure(picam2.create_preview_configuration(
                main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"}))
            picam2.start()
            try:
                best = None
                for _ in range(6):
                    bgr = picam2.capture_array()  # RGB888 == BGR byte order for OpenCV
                    if self.person.person_present(bgr):
                        owner, name = self._check_face(bgr)
                        return True, owner, name, bgr
                    best = bgr
                return False, False, None, best
            finally:
                picam2.stop()
                picam2.close()
        except Exception as e:
            print("[firmware] camera check failed:", e)
            return True, False, None, None  # fall back to thermal-only

    def _check_face(self, frame):
        """Return (is_owner, name). No face model → treat as unregistered."""
        if self.face is None:
            return False, None
        try:
            result = self.face.recognize_largest_face(frame)
            if result is None:
                return False, None
            _box, _label, _dist, name, is_match = result
            return is_match, name
        except Exception as e:
            print("[firmware] face check failed:", e)
            return False, None

    # ------------------------------------------------------------------ alarm
    def _trigger_alarm(self, frame=None, source="intrusion") -> None:
        if self.state != State.ALARM:
            self.state = State.ALARM
            self._log("ALARM CONFIRMED (%s)" % source)
            threading.Thread(target=self._run_alarm, daemon=True).start()
            if self._on_alarm:
                self._on_alarm({"frame": frame, "type": source})

    def _run_alarm(self) -> None:
        deadline = time.monotonic() + self.alarm_duration
        while time.monotonic() < deadline and self.state == State.ALARM:
            if self.buzzer:
                self.buzzer.on()   # active-low: GPIO LOW = sound
            self._toggle_led("red")
            time.sleep(0.25)
        self._silence_alarm()
        if self.state == State.ALARM:
            self._to_away()

    def _silence_alarm(self) -> None:
        if self.buzzer:
            try:
                self.buzzer.off()  # active-low: GPIO HIGH = silent
            except Exception:
                pass
        self._set_led("red", False)

    # -------------------------------------------------------------- voice SOS
    def _voice_loop(self) -> None:
        def on_sos(phrase):
            self._emit_event("voice_sos", phrase)
            self._log("VOICE SOS: '%s'" % phrase)
            self._trigger_alarm(source="voice_sos")
        try:
            self.voice.run(on_trigger=on_sos)
        except Exception as e:
            print("[firmware] voice loop error:", e)

    # ------------------------------------------------------------- LED helpers
    def _set_led(self, name, on) -> None:
        led = self.leds.get(name)
        if led is None:
            return
        try:
            led.on() if on else led.off()
        except Exception:
            pass

    def _toggle_led(self, name) -> None:
        led = self.leds.get(name)
        if led is None:
            return
        try:
            led.toggle()
        except Exception:
            pass

    # -------------------------------------------------------------- event hooks
    def _emit_event(self, event_type: str, details) -> None:
        if self._on_event:
            self._on_event(event_type, details)

    def _log(self, msg: str) -> None:
        print("[firmware] %s  %s" % (time.strftime("%H:%M:%S"), msg))

    # ------------------------------------------------------------------ stop
    def stop(self) -> None:
        self._stop.set()
        self._silence_alarm()
        for led in self.leds.values():
            try:
                led.off()
            except Exception:
                pass


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="RentSecure firmware daemon")
    ap.add_argument("--exit-delay", type=float, default=30.0)
    ap.add_argument("--entry-delay", type=float, default=15.0)
    ap.add_argument("--verify-window", type=float, default=8.0)
    ap.add_argument("--alarm-duration", type=float, default=60.0)
    args = ap.parse_args()

    fw = Firmware(
        exit_delay=args.exit_delay,
        entry_delay=args.entry_delay,
        verify_window=args.verify_window,
        alarm_duration=args.alarm_duration,
    )
    try:
        fw.run()
    except KeyboardInterrupt:
        print("\n[firmware] stopping")
    finally:
        fw.stop()


if __name__ == "__main__":
    main()

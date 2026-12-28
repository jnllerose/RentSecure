#!/usr/bin/env python3
"""
firmware.py — RentSecure device firmware (multi-sensor state machine daemon)
===========================================================================

The always-on controller that ties the sensors together using the verified
trigger logic (thermal AND YOLO fusion, then multi-frame face verification):

    HOME ──arm()──► EXIT_DELAY (30s) ──► AWAY (armed)
    AWAY ──door open──► ENTRY_DELAY (15s) ──► VERIFYING (8s)
       └──disarm()────────────────────────────► HOME

    VERIFYING → thermal heat + multi-frame YOLO person?
        ├─ no  → non-intrusion: log, stay silent, back to AWAY
        └─ yes → face recognized as owner across frames? → owner: log, back to AWAY
                 └─ unregistered / no face → ALARM (60s): buzzer + red LED
                                             + snapshot + 8s video + SMS

Voice SOS ("help") is active in both HOME and AWAY (cooldown configured in config.py).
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
    """RentSecure state machine with sensor fusion and multi-frame verification."""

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
        self.buzzer_enabled = True
        self._stop = threading.Event()
        self._face_lock = threading.Lock()

        self.reed = None
        self.buzzer = None
        self.leds: dict[str, object] = {}
        self.thermal_bus = None
        self.thermal_addr = None
        self.person = None
        self.face = None
        self.voice = None

        self._on_alarm = None        # callback hook: on_alarm(state_dict)
        self._on_event = None        # callback hook: on_event(event_type, details)
        self._on_door_change = None  # callback hook: on_door_change(is_open: bool)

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
            print(
                "[firmware] thermal: 0x%02X" % self.thermal_addr
                if self.thermal_addr
                else "[firmware] thermal: not found"
            )
        except Exception as e:
            print("[firmware] thermal init failed:", e)

    def _init_vision(self) -> None:
        try:
            from models import PersonDetector

            self.person = PersonDetector(
                MODELS["person_detector"], conf=MODELS.get("person_conf", 0.40)
            )
            print("[firmware] person detector:", getattr(self.person, "backend", "?"))
        except Exception as e:
            print("[firmware] person detector init failed:", e)

        self.reload_face_model()

    def reload_face_model(self) -> bool:
        """Load (or reload/clear) the trained owner LBPH face model from disk."""
        try:
            from pathlib import Path

            if Path(MODELS["face_recognizer"]).exists():
                from models import load_face_recognizer

                rec = load_face_recognizer()
                with self._face_lock:
                    self.face = rec
                print("[firmware] face recognizer loaded")
                return True
            with self._face_lock:
                self.face = None
        except Exception as e:
            print("[firmware] face recognizer init failed:", e)
        return False

    def _init_voice(self) -> None:
        try:
            if VOICE["engine"] == "vosk":
                from voice_trigger import VoskTrigger

                self.voice = VoskTrigger(
                    VOICE["vosk_model"],
                    VOICE["phrases"],
                    sample_rate=VOICE["sample_rate"],
                    cooldown=VOICE["cooldown_sec"],
                )
            else:
                from voice_trigger import WhisperTrigger

                self.voice = WhisperTrigger(
                    model_size=VOICE["whisper_model"],
                    sample_rate=VOICE["sample_rate"],
                    phrases=VOICE["phrases"],
                    cooldown=VOICE["cooldown_sec"],
                    rms_gate=VOICE.get("whisper_rms_gate", 180),
                    cpu_threads=2,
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

    @property
    def door_open(self) -> bool:
        return self._door_open()

    # ------------------------------------------------------------------ arming
    def arm(self) -> None:
        if self.state == State.HOME:
            self.state = State.EXIT_DELAY
            self._log("arming (exit delay)")
            threading.Thread(target=self._run_exit_delay, daemon=True).start()

    def disarm(self) -> None:
        if self.state in (
            State.AWAY,
            State.ENTRY_DELAY,
            State.EXIT_DELAY,
            State.VERIFYING,
            State.ALARM,
        ):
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
            self._set_led("green", True)  # Away = steady green
            self._log("armed (AWAY)")
            if self._door_open():
                self._log("door is OPEN at arming -> starting entry delay")
                self._on_door_open()

    # -------------------------------------------------------------- main loop
    def run(self) -> None:
        if self.voice is not None:
            threading.Thread(target=self._voice_loop, daemon=True).start()

        self._set_led("yellow", True)  # Home on boot
        self._log("running (HOME)")
        last_door = self._door_open()
        pending_door = last_door
        pending_since = time.monotonic()
        if self._on_door_change:
            self._on_door_change(last_door)

        while not self._stop.is_set():
            door = self._door_open()
            now = time.monotonic()
            if door != pending_door:
                pending_door = door
                pending_since = now
            elif door != last_door and (now - pending_since) >= 0.25:
                last_door = door
                self._log("door %s" % ("OPEN" if door else "CLOSED"))
                if self._on_door_change:
                    self._on_door_change(door)
                if door:
                    self._on_door_open()
            time.sleep(0.05)

    def _on_door_open(self) -> None:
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
        self._log("verifying (thermal + multi-frame YOLO/face)…")

        person, owner, face_name, frame, summary = self._verify()
        if self.state != State.VERIFYING:
            self._log("verification aborted (mode changed)")
            return
        if not person:
            self._emit_event("non_intrusion", summary or "no human verified")
            self._log("non-intrusion: %s" % (summary or "no human verified"))
            self._to_away()
            return
        if owner:
            self._emit_event("owner", "%s (%s)" % (face_name, summary))
            self._log("owner detected (%s): no alarm" % face_name)
            self._to_away()
            return
        # Unregistered person confirmed across multiple frames → intrusion + 8s clip
        self._trigger_alarm(frame=frame, source="intrusion", details=summary)

    def _to_away(self) -> None:
        self.state = State.AWAY
        self._set_led("green", True)

    # ------------------------------------------------------------ verification
    def _thermal_gate(self, max_wait: float) -> tuple[bool, int]:
        """Stage 1 (privacy-preserving): confirm human heat BEFORE opening camera.

        Polls AMG8833 at ~4 Hz for up to `max_wait` seconds. Counts cumulative
        hot readings (so brief movement doesn't wipe progress). Triggers once
        `thermal_hits >= 2` (~0.5 s when a person is present).
        """
        if self.thermal_bus is None or self.thermal_addr is None:
            return True, 0  # no sensor attached -> fall through to camera
        from test_thermal import read_pixels

        deadline = time.monotonic() + max_wait
        hits = 0
        sample_idx = 0
        while time.monotonic() < deadline and self.state == State.VERIFYING:
            t0 = time.monotonic()
            sample_idx += 1
            try:
                pixels = read_pixels(self.thermal_bus, self.thermal_addr)
                ambient = float(np.median(pixels))
                max_t = float(max(pixels))
                hot = sum(
                    1
                    for t in pixels
                    if t >= ambient + THERMAL["hot_delta_c"] and t > THERMAL["hot_min_c"]
                )
                strong_close = (
                    hot >= 2
                    and max_t >= (ambient + THERMAL["hot_delta_c"] + 1.0)
                    and max_t > 26.5
                )
                is_hot = hot >= THERMAL["hot_min_pixels"] or strong_close
                if is_hot:
                    hits += 1
                self._log(
                    "thermal %d: amb=%.1fC max=%.1fC hot=%d/%d hits=%d/2"
                    % (sample_idx, ambient, max_t, hot, THERMAL["hot_min_pixels"], hits)
                )
                if hits >= 2:
                    return True, hits
            except Exception as e:
                self._log("thermal read error: %s" % e)
            elapsed = time.monotonic() - t0
            if elapsed < 0.25:
                time.sleep(0.25 - elapsed)
        return False, hits

    def _verify(self, max_frames: int = 15):
        """Heat-first privacy-preserving verification: Thermal -> Camera (YOLO + LBPH).

        Stage 1 polls AMG8833 while OV5647 stays OFF. Only if sustained human
        heat is detected does Stage 2 open the camera, pause Voice SOS for full
        Pi 4B CPU headroom, flush stale frames, and verify person + registered
        face across multiple frames.

        Returns (person_confirmed, owner_confirmed, owner_name, best_frame, summary).
        """
        thermal_avail = self.thermal_bus is not None and self.thermal_addr is not None
        if self.person is None and not thermal_avail:
            return True, False, None, None, "sensors disabled"

        # Stage 1: Thermal heat gate (camera remains OFF)
        thermal_wait = min(4.0, max(2.0, self.verify_window * 0.5))
        thermal_ok, thermal_hits = self._thermal_gate(thermal_wait)
        if self.state != State.VERIFYING:
            return False, False, None, None, "aborted"
        if not thermal_ok:
            return (
                False,
                False,
                None,
                None,
                f"no heat detected (thermal_hits={thermal_hits})",
            )

        # Stage 2: Heat confirmed -> pause Voice SOS and open camera for YOLO + LBPH
        if self.voice is not None and hasattr(self.voice, "pause"):
            self.voice.pause()

        picam2 = None
        if self.person is not None:
            try:
                from picamera2 import Picamera2

                picam2 = Picamera2()
                picam2.configure(
                    picam2.create_preview_configuration(
                        main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"},
                        buffer_count=2,
                    )
                )
                picam2.start()
                # Flush initial stale/auto-exposure frames before verifying
                for _ in range(3):
                    picam2.capture_array()
                    time.sleep(0.05)
            except Exception as e:
                print("[firmware] camera start failed:", e)
                picam2 = None

        try:
            cam_window = max(4.0, self.verify_window - 2.0)
            deadline = time.monotonic() + cam_window
            frames_checked = 0
            person_hits = 0
            face_frames = 0
            owner_hits = 0
            unknown_hits = 0
            best_owner_name = None
            best_owner_dist = 999.0
            best_frame = None
            best_face_frame = None

            with self._face_lock:
                face_rec = self.face
            threshold = getattr(face_rec, "threshold", MODELS.get("face_threshold", 60.0))

            while (
                frames_checked < max_frames
                and time.monotonic() < deadline
                and self.state == State.VERIFYING
            ):
                t0 = time.monotonic()
                frames_checked += 1

                bgr = picam2.capture_array() if picam2 is not None else None
                dets = []
                has_person = False
                if bgr is not None and self.person is not None:
                    dets = self.person.detect(bgr)
                    has_person = len(dets) > 0
                    if has_person:
                        person_hits += 1
                        if best_frame is None:
                            best_frame = bgr
                elif bgr is None and self.person is None:
                    has_person = True
                    person_hits += 1

                face_msg = "skipped"
                if bgr is not None and has_person and face_rec is not None:
                    is_owner, name, dist, saw_face = self._check_face(bgr, face_rec, dets)
                    if saw_face:
                        face_frames += 1
                        best_face_frame = bgr
                        face_msg = "%s(%.1f,%s)" % (name, dist, "MATCH" if is_owner else "UNREG")
                        if is_owner:
                            owner_hits += 1
                            if dist < best_owner_dist:
                                best_owner_dist = dist
                                best_owner_name = name
                        else:
                            unknown_hits += 1
                    else:
                        face_msg = "NONE"
                elif bgr is not None and has_person:
                    face_msg = "no_model"

                self._log(
                    "verify %d/%d: person=%s face=%s"
                    % (frames_checked, max_frames, "YES" if has_person else "NO", face_msg)
                )

                if owner_hits >= 2:
                    chosen = best_face_frame if best_face_frame is not None else best_frame
                    summary = (
                        f"owner verified ({owner_hits}/{frames_checked} frames, "
                        f"thermal_hits={thermal_hits})"
                    )
                    return True, True, best_owner_name, chosen, summary

                elapsed = time.monotonic() - t0
                if elapsed < 0.28:
                    time.sleep(0.28 - elapsed)

            if self.state != State.VERIFYING:
                return False, False, None, None, "aborted"

            chosen_frame = best_face_frame if best_face_frame is not None else best_frame
            min_person_hits = 2 if (picam2 is not None and frames_checked >= 2) else 1
            person_ok = person_hits >= min_person_hits

            if not person_ok:
                summary = (
                    f"false alarm filtered: heat detected (hits={thermal_hits}), "
                    f"no human verified ({person_hits}/{frames_checked} frames)"
                )
                return False, False, None, chosen_frame, summary

            strong_single_owner = (
                owner_hits == 1
                and unknown_hits == 0
                and best_owner_dist <= (threshold - 8.0)
            )
            if owner_hits >= 2 or strong_single_owner:
                summary = (
                    f"owner verified ({owner_hits}/{frames_checked} frames, "
                    f"thermal_hits={thermal_hits})"
                )
                return True, True, best_owner_name, chosen_frame, summary

            summary = (
                f"heat + person verified (thermal={thermal_hits}, person={person_hits}/{frames_checked}, "
                f"faces={face_frames}, owner={owner_hits}, unknown={unknown_hits})"
            )
            return True, False, None, chosen_frame, summary
        finally:
            if picam2 is not None:
                try:
                    picam2.stop()
                    picam2.close()
                except Exception:
                    pass
                # Brief power-rail settle gap before any GSM LTE TX burst
                time.sleep(0.2)
            if self.voice is not None and hasattr(self.voice, "resume"):
                self.voice.resume()

    def _check_face(self, frame, face_rec=None, person_boxes=None):
        """Return (is_owner, name, distance, saw_face)."""
        rec = face_rec if face_rec is not None else self.face
        if rec is None:
            return False, None, 999.0, False
        try:
            result = rec.recognize_largest_face(frame, person_boxes=person_boxes)
            if result is None:
                return False, None, 999.0, False
            _box, _label, dist, name, is_match = result
            return bool(is_match), name, float(dist), True
        except Exception as e:
            print("[firmware] face check failed:", e)
            return False, None, 999.0, False

    # ------------------------------------------------------------------ alarm
    def _trigger_alarm(self, frame=None, source="intrusion", details="") -> None:
        if self.state != State.ALARM:
            self.state = State.ALARM
            self._log("ALARM CONFIRMED (%s) %s" % (source, details))
            threading.Thread(target=self._run_alarm, daemon=True).start()
            if self._on_alarm:
                self._on_alarm({"frame": frame, "type": source, "details": details})

    def _run_alarm(self) -> None:
        deadline = time.monotonic() + self.alarm_duration
        while time.monotonic() < deadline and self.state == State.ALARM:
            if self.buzzer and self.buzzer_enabled:
                self.buzzer.on()  # active-low: GPIO LOW = sound
            elif self.buzzer:
                self.buzzer.off()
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
            self._log("VOICE SOS: '%s'" % phrase)
            self._trigger_alarm(source="voice_sos", details="Heard wake phrase: %s" % phrase)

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

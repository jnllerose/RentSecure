#!/usr/bin/env python3
"""
firmware.py — RentSecure device firmware (multi-sensor state machine daemon)
===========================================================================

The always-on controller that ties the sensors together using instant,
privacy-preserving heat-first verification and sharpness-gated multi-frame
consensus voting:

    HOME ──arm()──► EXIT_DELAY (30s) ──► AWAY (armed)
    AWAY ──door open (t=0s)──► DOOR_WATCH (AMG8833 only; camera OFF)
       │                         ├─ persistent while door stays open (catches late intruders)
       │                         └─ +12s post-close tail (catches quick-slip intruders)
       └──disarm()──────────────────────────────────────────────────────► HOME

    DOOR_WATCH ──sliding heat hit (>=2 of last 6 samples)──► VERIFYING (camera ON, ~5.5s)
       ├─ no person verified → false alarm filtered (silent) → DOOR_WATCH (8s cooldown)
       ├─ owner consensus verified → auto-disarm to HOME (syncs mode to backend)
       └─ unknown / hidden face → ALARM immediately (0s extra delay):
                                  buzzer (60s) + red LED + snapshot + 8s MP4 + Push + SMS

Voice SOS is active in both HOME and AWAY (paused only while camera verification
or face enrollment is actively running on the Pi 4B).
"""

import collections
import statistics
import threading
import time
from enum import Enum

from config import BUZZER, CAMERA, LEDS, MODELS, REED, THERMAL, VOICE


class State(Enum):
    HOME = "home"
    EXIT_DELAY = "exit_delay"
    AWAY = "away"
    DOOR_WATCH = "door_watch"
    VERIFYING = "verifying"
    ALARM = "alarm"


def compute_people_count(frame_counts: list[int]) -> int:
    """Estimate how many people entered from per-frame YOLO person counts.

    Returns the highest simultaneous count k >= 2 observed on at least 2 frames
    (preventing 1-frame double-box glitches from inflating the count), or 1 if
    at least one person frame was observed.
    """
    if not frame_counts:
        return 0
    max_seen = max(frame_counts)
    for k in range(max_seen, 1, -1):
        if sum(1 for c in frame_counts if c >= k) >= 2:
            return k
    return 1


def evaluate_verification_votes(
    *,
    frames_checked: int,
    person_hits: int,
    max_person_conf: float,
    owner_votes: dict[str, int],
    owner_dists: dict[str, list[float]],
    unknown_votes: int,
    threshold: float,
    has_camera: bool,
    sprint_person_conf: float = 0.55,
    early: bool = False,
) -> tuple[str | None, str | None, float]:
    """Evaluate accumulated multi-frame vision votes.

    Returns (decision, owner_name, median_distance) where decision is:
      - early=True:  "owner", "intruder", or None (keep collecting frames)
      - early=False: "owner", "intruder", or "no_person"
    """
    best_name = None
    best_votes = 0
    best_med = 999.0
    best_min = 999.0
    if owner_votes:
        # Pick highest-vote identity; tie-break by lowest median LBPH distance
        ranked = sorted(
            owner_votes.items(),
            key=lambda kv: (-kv[1], float(statistics.median(owner_dists[kv[0]]))),
        )
        best_name, best_votes = ranked[0]
        dists = owner_dists[best_name]
        best_med = float(statistics.median(dists))
        best_min = float(min(dists))

    total_owner_votes = sum(owner_votes.values())
    total_face_votes = total_owner_votes + unknown_votes

    if early:
        # Fast owner clear (~1.2-1.8 s): >=3 sharp consistent matches, zero unknowns, clear margin
        if best_votes >= 3 and unknown_votes == 0 and best_med <= (threshold - 4.0):
            return "owner", best_name, best_med
        # Conservative early intruder alarm (~3-3.5 s): gives returning owner time to look up
        if (
            frames_checked >= 8
            and person_hits >= 3
            and unknown_votes >= 4
            and total_owner_votes == 0
        ):
            return "intruder", None, 999.0
        return None, None, 999.0

    # End-of-window person gate: >=2 person frames OR 1 high-confidence sprint frame
    min_person_hits = 2 if (has_camera and frames_checked >= 2) else 1
    person_ok = (person_hits >= min_person_hits) or (max_person_conf >= sprint_person_conf)
    if not person_ok:
        return "no_person", None, 999.0

    # Majority consensus clear (prevents 2 lucky borderline frames against many UNREG from clearing)
    if (
        best_name is not None
        and best_votes >= 2
        and total_face_votes > 0
        and (best_votes / float(total_face_votes)) >= 0.65
        and best_med <= (threshold - 2.0)
    ):
        return "owner", best_name, best_med

    # Unmistakable single-glance clear (e.g., owner turned head away except 1 crystal-clear frame)
    if (
        best_name is not None
        and best_votes == 1
        and unknown_votes == 0
        and total_face_votes == 1
        and best_min <= (threshold - 12.0)
    ):
        return "owner", best_name, best_min

    # Person verified without owner consensus (unknown face, hidden/masked face, or no model)
    return "intruder", None, 999.0


class Firmware:
    """RentSecure state machine with instant thermal door-watch & consensus verification."""

    def __init__(
        self,
        exit_delay: float = 30.0,
        entry_delay: float = 0.0,
        verify_window: float = 6.0,
        alarm_duration: float = 60.0,
        post_close_watch: float = 12.0,
        false_alarm_cooldown: float = 8.0,
        thermal_poll_interval: float = 0.25,
        verify_frame_interval: float = 0.28,
        init_hardware: bool = True,
    ):
        self.exit_delay = max(0.0, float(exit_delay))
        self.entry_delay = max(0.0, float(entry_delay))
        self.verify_window = max(2.0, float(verify_window))
        self.alarm_duration = max(1.0, float(alarm_duration))
        self.post_close_watch = max(0.0, float(post_close_watch))
        self.false_alarm_cooldown = max(0.0, float(false_alarm_cooldown))
        self.thermal_poll_interval = max(0.005, float(thermal_poll_interval))
        self.verify_frame_interval = max(0.005, float(verify_frame_interval))

        self.state = State.HOME
        self._pre_alarm_state = State.HOME
        self._require_paired = bool(init_hardware)
        self.buzzer_enabled = True
        self.voice_sos_enabled = True
        self._stop = threading.Event()
        self._state_lock = threading.RLock()
        self._face_lock = threading.Lock()
        self._thermal_lock = threading.Lock()
        self._thermal_baseline: list[float] | None = None

        self.reed = None
        self.buzzer = None
        self.leds: dict[str, object] = {}
        self.thermal_bus = None
        self.thermal_addr = None
        self.person = None
        self.face = None
        self.voice = None

        self._on_alarm = None           # callback hook: on_alarm(state_dict)
        self._on_event = None           # callback hook: on_event(event_type, details)
        self._on_door_change = None     # callback hook: on_door_change(is_open: bool)
        self._on_mode_change = None     # callback hook: on_mode_change(mode: "Home" | "Away")
        self._before_camera_open = None  # callback hook: stop any preview before opening Picamera2

        if init_hardware:
            self._init_gpio()
            self._init_thermal()
            self._init_vision()
            self._init_voice()

    # ------------------------------------------------------------------ setup
    def _init_gpio(self) -> None:
        try:
            from gpiozero import Button, LED

            self.reed = Button(REED["gpio"], pull_up=True, bounce_time=0.05)
            self.buzzer = LED(
                BUZZER["gpio"],
                active_high=BUZZER.get("active_high", False),
                initial_value=False,
            )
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
            from models import load_person_detector

            self.person = load_person_detector()
            print("[firmware] person detector loaded:", MODELS["person_detector"])
        except Exception as e:
            print("[firmware] person detector unavailable:", e)
        self.reload_face_model()

    def reload_face_model(self) -> bool:
        """Load or hot-reload the on-device LBPH face model."""
        try:
            from models import load_face_recognizer

            rec = load_face_recognizer()
            with self._face_lock:
                self.face = rec
            backend = getattr(rec, "backend", "lbph")
            print(
                "[firmware] face recognizer loaded: %s (threshold=%.1f)"
                % (backend, float(getattr(rec, "threshold", 60.0)))
            )
            return True
        except Exception as e:
            with self._face_lock:
                self.face = None
            print("[firmware] face recognizer unavailable:", e)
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
                    min_conf=VOICE.get("vosk_min_conf", 0.78),
                    rms_gate=VOICE.get("vosk_rms_gate", 1400),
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

    def set_voice_sos_enabled(self, enabled: bool) -> None:
        """Enable or disable Voice SOS alerts according to user app settings."""
        enabled = bool(enabled)
        changed = self.voice_sos_enabled != enabled
        self.voice_sos_enabled = enabled
        if changed:
            self._log("voice SOS alerts %s (app settings)" % ("ENABLED" if enabled else "DISABLED"))
        if self.voice is not None:
            if not enabled and hasattr(self.voice, "pause"):
                self.voice.pause()
            elif enabled and self.state != State.VERIFYING and hasattr(self.voice, "resume"):
                self.voice.resume()

    # -------------------------------------------------------------- door state
    def _door_open(self) -> bool:
        if self.reed is None:
            return False
        normally_open = REED.get("normally_open", True)
        return (not self.reed.is_pressed) if normally_open else self.reed.is_pressed

    @property
    def door_open(self) -> bool:
        return self._door_open()

    @property
    def alarm_active(self) -> bool:
        return self.state == State.ALARM

    # ------------------------------------------------------------------ arming
    def arm(self, notify_mode_change: bool = False) -> None:
        started = False
        with self._state_lock:
            if self.state == State.HOME:
                self.state = State.EXIT_DELAY
                started = True
        if started:
            with self._thermal_lock:
                self._thermal_baseline = None
            self._set_led("green", False)
            self._log("arming (exit delay %.0fs)" % self.exit_delay)
            if notify_mode_change and self._on_mode_change:
                self._on_mode_change("Away")
            threading.Thread(target=self._run_exit_delay, daemon=True).start()

    def disarm(self, notify_mode_change: bool = False) -> None:
        changed = False
        with self._state_lock:
            if self.state in (
                State.AWAY,
                State.DOOR_WATCH,
                State.EXIT_DELAY,
                State.VERIFYING,
                State.ALARM,
            ):
                self.state = State.HOME
                changed = True
        if changed:
            self._silence_alarm()
            self._set_led("yellow", False)
            self._set_led("red", False)
            self._set_led("green", True)  # Home / Standby = steady green
            self._log("disarmed (HOME)")
            if notify_mode_change and self._on_mode_change:
                self._on_mode_change("Home")

    def _run_exit_delay(self) -> None:
        deadline = time.monotonic() + self.exit_delay
        while time.monotonic() < deadline and self.state == State.EXIT_DELAY and not self._stop.is_set():
            self._toggle_led("yellow")
            time.sleep(min(0.5, max(0.01, deadline - time.monotonic())))
        became_away = False
        with self._state_lock:
            if self.state == State.EXIT_DELAY:
                self.state = State.AWAY
                became_away = True
        if became_away:
            self._set_led("green", False)
            self._set_led("yellow", True)  # Away / Armed = steady yellow
            self._log("armed (AWAY)")
            if self._door_open():
                self._log("door is OPEN at arming -> starting instant DOOR_WATCH")
                self._on_door_open()
            else:
                self._update_thermal_baseline(reset=True)

    # -------------------------------------------------------------- main loop
    def run(self) -> None:
        if self.voice is not None:
            threading.Thread(target=self._voice_loop, daemon=True).start()

        self._set_led("yellow", False)
        self._set_led("green", True)  # Home / Standby on boot = steady green
        self._log("running (HOME)")
        last_door = self._door_open()
        pending_door = last_door
        pending_since = time.monotonic()
        last_bg_sample = 0.0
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
            if (
                self.state == State.AWAY
                and not door
                and (now - last_bg_sample) >= 2.0
            ):
                self._update_thermal_baseline(reset=False)
                last_bg_sample = now
            time.sleep(0.05)

    def _on_door_open(self) -> None:
        should_watch = False
        with self._state_lock:
            if self.state == State.AWAY:
                self.state = State.DOOR_WATCH
                should_watch = True
        if should_watch:
            self._log("door opened while armed -> instant DOOR_WATCH (thermal active, camera OFF)")
            threading.Thread(target=self._run_door_watch, daemon=True).start()

    def _to_away(self) -> None:
        with self._state_lock:
            if self.state in (State.DOOR_WATCH, State.VERIFYING, State.ALARM):
                self.state = State.AWAY
        self._set_led("green", False)
        self._set_led("yellow", True)  # Away / Armed = steady yellow

    # --------------------------------------------------- stage 1: door watch
    def _read_thermal_pixels(self) -> list[float] | None:
        if self.thermal_bus is None or self.thermal_addr is None:
            return None
        from test_thermal import read_pixels

        with self._thermal_lock:
            return read_pixels(self.thermal_bus, self.thermal_addr)

    def _update_thermal_baseline(self, reset: bool = False) -> None:
        """Learn/update per-pixel empty-room baseline while AWAY with door closed.

        Cancels static warm enclosure bezel edges and prevents a person standing
        close to the 8x8 sensor from dragging the frame median upward.
        """
        if self.thermal_bus is None or self.thermal_addr is None:
            return
        try:
            pixels = self._read_thermal_pixels()
        except Exception:
            return
        if not pixels:
            return
        with self._thermal_lock:
            if reset or self._thermal_baseline is None or len(self._thermal_baseline) != len(pixels):
                self._thermal_baseline = [float(p) for p in pixels]
            else:
                alpha = 0.25
                self._thermal_baseline = [
                    (1.0 - alpha) * b + alpha * float(p)
                    for b, p in zip(self._thermal_baseline, pixels)
                ]

    def _sample_thermal(
        self, baseline: list[float] | None = None
    ) -> tuple[bool, float, float, int, int, int]:
        """Take one AMG8833 reading.

        Returns (is_hot, ambient_c, max_c, hot_pixels, spatial_hot, baseline_hot).
        """
        pixels = self._read_thermal_pixels()
        if pixels is None:
            return True, 0.0, 0.0, 0, 0, 0  # no sensor attached -> fall through to camera
        ambient = float(statistics.median(pixels))
        max_t = float(max(pixels))
        hot_delta = float(THERMAL.get("hot_delta_c", 1.75))
        bg_delta = float(THERMAL.get("baseline_delta_c", 1.5))
        hot_min = float(THERMAL.get("hot_min_c", 25.0))
        hot_min_px = int(THERMAL.get("hot_min_pixels", 3))

        spatial_hot = sum(
            1 for t in pixels if t >= ambient + hot_delta and t > hot_min
        )
        baseline_hot = 0
        if baseline is not None and len(baseline) == len(pixels):
            baseline_hot = sum(
                1
                for t, b in zip(pixels, baseline)
                if t >= b + bg_delta and t > hot_min
            )
        strong_close = (
            spatial_hot >= 2
            and max_t >= (ambient + max(hot_delta + 1.25, 3.0))
            and max_t > 27.5
        )
        hot = max(spatial_hot, baseline_hot)
        is_hot = hot >= hot_min_px or strong_close
        return is_hot, ambient, max_t, hot, spatial_hot, baseline_hot

    def _run_door_watch(self) -> None:
        """Instant, persistent thermal-only watch (Stage 1).

        - Starts at t=0s when the door opens (optional entry_delay defaults to 0s).
        - Polls AMG8833 at ~4 Hz with a 12-sample (~3.0 s) sliding window and
          per-pixel AWAY baseline subtraction (with spatial fallback when armed
          with the door already open).
        - Stays active for the entire time the door remains open (catching late /
          hesitant intruders) PLUS `post_close_watch` seconds after the door
          closes (catching quick-slip intruders who shut the door immediately).
        - Keeps OV5647 completely OFF until sustained body heat (>=2 hits in
          the sliding window) triggers Stage 2 camera verification.
        """
        if self.entry_delay > 0:
            deadline = time.monotonic() + self.entry_delay
            while time.monotonic() < deadline and self.state == State.DOOR_WATCH and not self._stop.is_set():
                self._toggle_led("yellow")
                time.sleep(min(0.2, max(0.01, deadline - time.monotonic())))
            self._set_led("yellow", False)

        window_len = max(2, int(THERMAL.get("confirm_window", 12)))
        recent_hot: collections.deque[int] = collections.deque(maxlen=window_len)
        with self._thermal_lock:
            watch_bg = list(self._thermal_baseline) if self._thermal_baseline is not None else None
        closed_since: float | None = None
        cooldown_until = 0.0
        logged_false_alarm = False
        sample_idx = 0
        thermal_avail = self.thermal_bus is not None and self.thermal_addr is not None

        while self.state == State.DOOR_WATCH and not self._stop.is_set():
            t0 = time.monotonic()

            if self._door_open():
                closed_since = None
            else:
                if closed_since is None:
                    closed_since = t0
                    self._log(
                        "door closed -> continuing thermal tail for %.0fs"
                        % self.post_close_watch
                    )
                if (t0 - closed_since) >= self.post_close_watch:
                    if not logged_false_alarm:
                        self._emit_event(
                            "non_intrusion",
                            "door opened/closed with no human heat detected",
                        )
                        self._log("non-intrusion: door closed and no heat detected")
                    self._to_away()
                    return

            if t0 < cooldown_until:
                time.sleep(self.thermal_poll_interval)
                continue

            sample_idx += 1
            heat_confirmed = False
            hits = 0
            if not thermal_avail:
                heat_confirmed = True
            else:
                try:
                    is_hot, ambient, max_t, hot, sp_hot, bg_hot = self._sample_thermal(
                        baseline=watch_bg
                    )
                    recent_hot.append(1 if is_hot else 0)
                    hits = sum(recent_hot)
                    if is_hot or sample_idx <= 2 or sample_idx % 8 == 0:
                        self._log(
                            "thermal %d: amb=%.1fC max=%.1fC hot=%d/%d (sp=%d bg=%d) win_hits=%d/2"
                            % (
                                sample_idx,
                                ambient,
                                max_t,
                                hot,
                                THERMAL["hot_min_pixels"],
                                sp_hot,
                                bg_hot,
                                hits,
                            )
                        )
                    if hits >= 2:
                        heat_confirmed = True
                except Exception as e:
                    self._log("thermal read error: %s" % e)

            if heat_confirmed:
                recent_hot.clear()
                with self._state_lock:
                    if self.state != State.DOOR_WATCH:
                        return
                    self.state = State.VERIFYING

                self._log("heat confirmed -> Stage 2 camera verification (YOLO + face consensus)…")
                decision, owner_name, frame, summary, people_count = self._verify_camera(
                    thermal_hits=hits
                )

                if self.state != State.VERIFYING:
                    self._log("verification aborted (mode changed)")
                    return

                if decision == "owner":
                    ppl_label = "1 person" if people_count == 1 else f"{people_count} people"
                    self._emit_event(
                        "owner",
                        "Owner verified (%s · %s) — auto-disarmed (%s)"
                        % (owner_name, ppl_label, summary),
                    )
                    self._log(
                        "owner verified (%s, %s): auto-disarming to HOME"
                        % (owner_name, ppl_label)
                    )
                    self.disarm(notify_mode_change=True)
                    return

                if decision == "intruder":
                    # 2A: fire alarm immediately (0 s extra delay) so 8s clip catches entry
                    self._trigger_alarm(
                        frame=frame,
                        source="intrusion",
                        details=summary,
                        people_count=people_count,
                    )
                    return

                # decision == "no_person": heat was non-human -> silent filter, keep watching
                self._emit_event("non_intrusion", summary or "no human verified")
                self._log("non-intrusion: %s" % (summary or "no human verified"))
                logged_false_alarm = True
                # Adapt watch baseline to the warm empty doorway so a sunny hallway
                # does not re-trigger repeatedly while still catching a late intruder.
                if thermal_avail and watch_bg is not None:
                    try:
                        px = self._read_thermal_pixels()
                        if px and len(px) == len(watch_bg):
                            watch_bg = [float(p) for p in px]
                    except Exception:
                        pass
                with self._state_lock:
                    if self.state != State.VERIFYING:
                        return
                    self.state = State.DOOR_WATCH
                cooldown_until = time.monotonic() + self.false_alarm_cooldown
                continue

            elapsed = time.monotonic() - t0
            if elapsed < self.thermal_poll_interval:
                time.sleep(self.thermal_poll_interval - elapsed)

    # ------------------------------------------- stage 2: camera verification
    def _open_camera(self):
        """Open Picamera2 for Stage 2 verification and flush initial warmup frames."""
        from picamera2 import Picamera2

        picam2 = Picamera2()
        picam2.configure(
            picam2.create_preview_configuration(
                main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"},
                buffer_count=2,
            )
        )
        picam2.start()
        for _ in range(3):
            picam2.capture_array()
            time.sleep(0.05)
        return picam2

    def _verify_camera(self, thermal_hits: int = 0, max_frames: int = 15):
        """Stage 2 verification after heat is confirmed.

        Pauses Voice SOS for full Pi 4B CPU headroom, opens OV5647, runs
        IR-normalized YOLOv8n + sharpness-gated consensus LBPH across all
        detected person boxes.

        Returns (decision, owner_name, best_frame, summary, people_count) where decision is
        "owner", "intruder", or "no_person".
        """
        thermal_avail = self.thermal_bus is not None and self.thermal_addr is not None
        if self.person is None and not thermal_avail:
            return "intruder", None, None, "sensors disabled", 1

        if self.voice is not None and hasattr(self.voice, "pause"):
            self.voice.pause()

        picam2 = None
        try:
            if self._before_camera_open is not None:
                try:
                    self._before_camera_open()
                except Exception as e:
                    print("[firmware] before_camera_open hook error:", e)

            cam_failed = False
            if self.person is not None:
                for attempt in range(2):
                    try:
                        picam2 = self._open_camera()
                        cam_failed = False
                        break
                    except Exception as e:
                        cam_failed = True
                        print("[firmware] camera start failed (attempt %d/2): %s" % (attempt + 1, e))
                        picam2 = None
                        if attempt == 0:
                            time.sleep(0.6)
                if cam_failed and picam2 is None:
                    return (
                        "no_person",
                        None,
                        None,
                        f"camera busy/unavailable during verification (thermal_hits={thermal_hits})",
                        0,
                    )
            cam_window = max(3.5, self.verify_window)
            deadline = time.monotonic() + cam_window
            frames_checked = 0
            person_hits = 0
            frame_person_counts: list[int] = []
            max_person_conf = 0.0
            face_frames = 0
            blur_frames = 0
            owner_votes: dict[str, int] = {}
            owner_dists: dict[str, list[float]] = {}
            unknown_votes = 0
            best_frame = None
            best_face_frame = None

            with self._face_lock:
                face_rec = self.face
            threshold = float(getattr(face_rec, "threshold", MODELS.get("face_threshold", 70.0)))
            min_sharpness = float(MODELS.get("min_face_sharpness", 8.0))
            sprint_conf = float(MODELS.get("sprint_person_conf", 0.55))

            while (
                frames_checked < max_frames
                and time.monotonic() < deadline
                and self.state == State.VERIFYING
                and not self._stop.is_set()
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
                        frame_person_counts.append(len(dets))
                        frame_conf = max(
                            (float(d[4]) for d in dets if len(d) >= 5),
                            default=float(MODELS.get("person_conf", 0.26)),
                        )
                        if frame_conf > max_person_conf:
                            max_person_conf = frame_conf
                        if best_frame is None:
                            best_frame = bgr
                elif bgr is None and self.person is None:
                    has_person = True
                    person_hits += 1
                    frame_person_counts.append(1)
                    max_person_conf = 1.0

                face_msg = "skipped"
                if bgr is not None and has_person and face_rec is not None:
                    outcome, name, dist = self._check_faces(
                        bgr, face_rec, dets, min_sharpness=min_sharpness
                    )
                    if outcome == "owner":
                        face_frames += 1
                        best_face_frame = bgr
                        owner_votes[name] = owner_votes.get(name, 0) + 1
                        owner_dists.setdefault(name, []).append(dist)
                        face_msg = "%s(%.1f,MATCH)" % (name, dist)
                    elif outcome == "unknown":
                        face_frames += 1
                        best_face_frame = bgr
                        unknown_votes += 1
                        face_msg = "unknown(%.1f,UNREG)" % dist
                    elif outcome == "blur":
                        blur_frames += 1
                        face_msg = "BLUR(skipped)"
                    else:
                        face_msg = "NONE"
                elif bgr is not None and has_person:
                    face_msg = "no_model"

                self._log(
                    "verify %d/%d: person=%s face=%s"
                    % (frames_checked, max_frames, "YES" if has_person else "NO", face_msg)
                )

                early_dec, early_name, early_med = evaluate_verification_votes(
                    frames_checked=frames_checked,
                    person_hits=person_hits,
                    max_person_conf=max_person_conf,
                    owner_votes=owner_votes,
                    owner_dists=owner_dists,
                    unknown_votes=unknown_votes,
                    threshold=threshold,
                    has_camera=picam2 is not None,
                    sprint_person_conf=sprint_conf,
                    early=True,
                )
                if early_dec == "owner":
                    ppl = compute_people_count(frame_person_counts)
                    chosen = best_face_frame if best_face_frame is not None else best_frame
                    summary = (
                        f"owner consensus ({owner_votes[early_name]}/{frames_checked} frames, "
                        f"med={early_med:.1f}, people={ppl}, thermal={thermal_hits})"
                    )
                    return "owner", early_name, chosen, summary, ppl
                if early_dec == "intruder":
                    ppl = compute_people_count(frame_person_counts)
                    chosen = best_face_frame if best_face_frame is not None else best_frame
                    summary = (
                        f"intruder consensus (people={ppl}, thermal={thermal_hits}, "
                        f"person={person_hits}/{frames_checked}, unknown={unknown_votes}, "
                        f"blur={blur_frames})"
                    )
                    return "intruder", None, chosen, summary, ppl

                elapsed = time.monotonic() - t0
                if elapsed < self.verify_frame_interval:
                    time.sleep(self.verify_frame_interval - elapsed)

            if self.state != State.VERIFYING:
                return "no_person", None, None, "aborted", 0

            chosen_frame = best_face_frame if best_face_frame is not None else best_frame
            decision, best_name, best_med = evaluate_verification_votes(
                frames_checked=frames_checked,
                person_hits=person_hits,
                max_person_conf=max_person_conf,
                owner_votes=owner_votes,
                owner_dists=owner_dists,
                unknown_votes=unknown_votes,
                threshold=threshold,
                has_camera=picam2 is not None,
                sprint_person_conf=sprint_conf,
                early=False,
            )

            if decision == "no_person":
                summary = (
                    f"false alarm filtered: heat detected (hits={thermal_hits}), "
                    f"no human verified ({person_hits}/{frames_checked} frames, "
                    f"max_conf={max_person_conf:.2f})"
                )
                return "no_person", None, chosen_frame, summary, 0

            ppl = compute_people_count(frame_person_counts)
            if decision == "owner":
                summary = (
                    f"owner consensus ({owner_votes[best_name]}/{frames_checked} frames, "
                    f"med={best_med:.1f}, people={ppl}, unknown={unknown_votes}, thermal={thermal_hits})"
                )
                return "owner", best_name, chosen_frame, summary, ppl

            total_owner = sum(owner_votes.values())
            summary = (
                f"heat + person verified (people={ppl}, thermal={thermal_hits}, "
                f"person={person_hits}/{frames_checked}, max_conf={max_person_conf:.2f}, "
                f"faces={face_frames}, owner={total_owner}, unknown={unknown_votes}, "
                f"blur={blur_frames})"
            )
            return "intruder", None, chosen_frame, summary, ppl
        finally:
            if picam2 is not None:
                try:
                    picam2.stop()
                    picam2.close()
                except Exception:
                    pass
                # Brief power-rail settle gap before any GSM LTE TX burst
                time.sleep(0.2)
            if self.voice is not None and self.voice_sos_enabled and hasattr(self.voice, "resume"):
                self.voice.resume()

    def _check_faces(
        self,
        frame,
        face_rec=None,
        person_boxes=None,
        min_sharpness: float = 35.0,
    ) -> tuple[str, str | None, float]:
        """Inspect all faces inside YOLO person boxes with blur filtering.

        Returns (outcome, name, distance) where outcome is one of:
          "owner"   — at least one sharp face matched an enrolled identity
          "unknown" — sharp face(s) seen, none matched an enrolled identity
          "blur"    — face(s) detected, all rejected for motion blur
          "none"    — no valid face detected
        """
        rec = face_rec if face_rec is not None else self.face
        if rec is None:
            return "none", None, 999.0
        try:
            if hasattr(rec, "recognize_person_faces") and person_boxes is not None:
                results = rec.recognize_person_faces(frame, person_boxes)
            elif hasattr(rec, "recognize_largest_face"):
                single = rec.recognize_largest_face(frame, person_boxes=person_boxes)
                if single is None:
                    results = []
                else:
                    box, label, dist, name, is_match = single
                    results = [{
                        "box": box,
                        "label": label,
                        "distance": float(dist),
                        "name": name,
                        "match": bool(is_match),
                        "sharpness": 100.0,
                    }]
            else:
                return "none", None, 999.0
        except Exception as e:
            print("[firmware] face check failed:", e)
            return "none", None, 999.0

        valid = [r for r in results if r.get("name") != "rejected"]
        if not valid:
            return "none", None, 999.0

        sharp_owners = []
        sharp_unknowns = []
        saw_blur = False
        for r in valid:
            sharpness = float(r.get("sharpness", 100.0))
            if sharpness < min_sharpness:
                saw_blur = True
                continue
            dist = float(r.get("distance", 999.0))
            if r.get("match"):
                sharp_owners.append((dist, str(r.get("name") or "owner")))
            else:
                sharp_unknowns.append(dist)

        if sharp_owners:
            sharp_owners.sort(key=lambda item: item[0])
            best_dist, best_name = sharp_owners[0]
            return "owner", best_name, best_dist
        if sharp_unknowns:
            return "unknown", "unknown", min(sharp_unknowns)
        if saw_blur:
            return "blur", None, 999.0
        return "none", None, 999.0

    # ------------------------------------------------------------------ alarm
    def _trigger_alarm(
        self, frame=None, source="intrusion", details="", people_count: int = 1
    ) -> None:
        triggered = False
        with self._state_lock:
            if self.state != State.ALARM:
                self._pre_alarm_state = self.state
                self.state = State.ALARM
                triggered = True
        if triggered:
            self._log("ALARM CONFIRMED (%s) %s" % (source, details))
            threading.Thread(target=self._run_alarm, daemon=True).start()
            if self._on_alarm:
                self._on_alarm(
                    {
                        "frame": frame,
                        "type": source,
                        "details": details,
                        "people_count": int(people_count),
                    }
                )

    def _run_alarm(self) -> None:
        deadline = time.monotonic() + self.alarm_duration
        while time.monotonic() < deadline and self.state == State.ALARM and not self._stop.is_set():
            if self.buzzer and self.buzzer_enabled:
                self.buzzer.on()  # active-low: GPIO LOW = sound
            elif self.buzzer:
                self.buzzer.off()
            self._toggle_led("red")
            time.sleep(min(0.25, max(0.01, deadline - time.monotonic())))
        self._silence_alarm()
        if self.state == State.ALARM:
            if self._pre_alarm_state == State.HOME:
                with self._state_lock:
                    if self.state == State.ALARM:
                        self.state = State.HOME
                self._set_led("yellow", False)
                self._set_led("green", True)  # Home / Standby = steady green
                self._log("alarm ended -> returning to HOME (was disarmed)")
            else:
                self._to_away()
                if self._door_open():
                    self._log("door still OPEN after alarm -> resuming DOOR_WATCH")
                    self._on_door_open()

    def silence_alarm(self) -> bool:
        """Immediately stop the buzzer and red LED without changing armed/disarmed mode."""
        was_alarm = False
        target_home = False
        with self._state_lock:
            if self.state == State.ALARM:
                was_alarm = True
                target_home = self._pre_alarm_state == State.HOME
                self.state = State.HOME if target_home else State.AWAY
        self._silence_alarm()
        if was_alarm:
            if target_home:
                self._set_led("yellow", False)
                self._set_led("green", True)
                self._log("alarm silenced -> returning to HOME")
            else:
                self._set_led("green", False)
                self._set_led("yellow", True)
                self._log("alarm silenced -> remaining AWAY")
        return was_alarm

    def _silence_alarm(self) -> None:
        if self.buzzer:
            try:
                self.buzzer.off()  # active-low: GPIO HIGH = silent
            except Exception:
                pass
        self._set_led("red", False)

    # -------------------------------------------------------------- voice SOS
    def _is_paired(self) -> bool:
        if not self._require_paired:
            return True
        try:
            from device_identity import load_identity

            ident = load_identity()
            return bool(ident and ident.get("paired", False))
        except Exception:
            return False

    def _voice_loop(self) -> None:
        def on_sos(phrase):
            if not self._is_paired():
                self._log("VOICE SOS ignored (device unpaired): '%s'" % phrase)
                return
            if not self.voice_sos_enabled:
                self._log("VOICE SOS ignored (disabled in app settings): '%s'" % phrase)
                return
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
    ap.add_argument("--entry-delay", type=float, default=0.0)
    ap.add_argument("--verify-window", type=float, default=6.0)
    ap.add_argument("--post-close-watch", type=float, default=12.0)
    ap.add_argument("--alarm-duration", type=float, default=60.0)
    args = ap.parse_args()

    fw = Firmware(
        exit_delay=args.exit_delay,
        entry_delay=args.entry_delay,
        verify_window=args.verify_window,
        post_close_watch=args.post_close_watch,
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

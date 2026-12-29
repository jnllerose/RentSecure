#!/usr/bin/env python3
"""Cloud sync — heartbeat, door status, fast preview, 8s intrusion clip, offline queue."""

import json
import threading
import time
from pathlib import Path

from backend_client import BackendClient
from device_identity import load_identity, mark_paired
from offline_queue import OfflineQueue

CONFIG_CACHE_PATH = Path(__file__).resolve().parent / ".synced_config.json"

# Map firmware-internal event types to the backend's EventType enum.
EVENT_TYPE_MAP = {
    "intrusion": "Intrusion",
    "voice_sos": "Voice SOS",
}


class CloudSync:
    def __init__(
        self,
        base_url=None,
        firmware="1.0.0",
        heartbeat_interval=5.0,
        flush_interval=30.0,
        gsm=None,
        contacts=None,
        media=None,
        clip_duration=8.0,
    ):
        identity = load_identity()
        if identity is None:
            raise RuntimeError(
                "Device not provisioned. Run: python3 device_identity.py"
            )
        self.client = BackendClient.from_identity(identity, base_url=base_url)
        self.queue = OfflineQueue(client=self.client)
        self.firmware = firmware
        self.heartbeat_interval = heartbeat_interval
        self.flush_interval = flush_interval
        self.clip_duration = clip_duration
        self.gsm = gsm
        self._cli_contacts = list(contacts or [])
        self.contacts = list(self._cli_contacts)
        self.settings = {
            "intrusion_alerts": True,
            "voice_sos_alerts": True,
            "device_sounds": True,
            "snapshot_alerts": True,
            "acknowledgment_seconds": 30,
        }
        self._load_cached_config()
        self.media = media
        self._firmware = None
        self._stop = threading.Event()
        self._preview_stop = threading.Event()
        self._capture_cancel = threading.Event()
        self._preview_thread = None
        self._capture_thread = None
        self._door_lock = threading.Lock()
        self._pending_door = None
        self._door_signal = threading.Event()
        self._mode_lock = threading.Lock()
        self._pending_mode = None
        self._mode_signal = threading.Event()
        self._hb_signal = threading.Event()
        self._pending_silenced = False

    def attach(self, firmware):
        """Wire cloud sync into a Firmware instance (sets its event hooks)."""

        def on_event(event_type, details):
            backend_type = EVENT_TYPE_MAP.get(event_type, "Device Status")
            title = str(details) if details else event_type
            self.report(backend_type, title)

        def on_door_change(is_open):
            with self._door_lock:
                self._pending_door = bool(is_open)
            self._door_signal.set()

        def on_mode_change(mode):
            if mode not in ("Home", "Away"):
                return
            with self._mode_lock:
                self._pending_mode = mode
            self._mode_signal.set()

        def on_alarm(state):
            self._hb_signal.set()
            threading.Thread(
                target=self._handle_alarm, args=(state or {},), daemon=True
            ).start()

        firmware._on_event = on_event
        firmware._on_alarm = on_alarm
        firmware._on_door_change = on_door_change
        firmware._on_mode_change = on_mode_change
        self._firmware = firmware
        return self

    def _handle_alarm(self, state):
        """Send primary SMS + snapshot immediately, record 8s clip, and escalate SMS."""
        alarm_type = state.get("type", "intrusion")
        verify_details = state.get("details", "")
        frame = state.get("frame")
        people_count = max(1, int(state.get("people_count") or 1))

        if alarm_type == "voice_sos" and not self.settings.get("voice_sos_alerts", True):
            print("[cloud] voice SOS alert suppressed (disabled in app settings)")
            return

        if alarm_type == "intrusion" and not self.settings.get("intrusion_alerts", True):
            print("[cloud] intrusion alert suppressed (disabled in app settings)")
            return

        want_snap = bool(self.settings.get("snapshot_alerts", True))
        image_url, media_path = self._capture_snapshot(frame) if want_snap else (None, None)

        if alarm_type == "voice_sos":
            ok, event_id = self.report(
                "Voice SOS",
                "Voice SOS triggered",
                details=verify_details,
                image_url=image_url,
                media_path=media_path,
            )
            self._start_sms_escalation(
                event_id,
                "voice_sos",
                "RentSecure VOICE SOS: Emergency phrase heard! Reply OK if safe.",
            )
            return

        ppl_word = "person" if people_count == 1 else "people"
        title = (
            "Unregistered person detected (1 person)"
            if people_count == 1
            else f"Unregistered people detected ({people_count} people)"
        )
        recording_note = (
            f"{people_count} {ppl_word} entered · {verify_details} · recording {int(self.clip_duration)}s clip…"
            if self.media is not None and verify_details
            else (
                f"{people_count} {ppl_word} entered · Recording {int(self.clip_duration)}s clip…"
                if self.media is not None
                else f"{people_count} {ppl_word} entered · {verify_details}".strip(" ·")
            )
        )
        ok, event_id = self.report(
            "Intrusion",
            title,
            details=recording_note,
            image_url=image_url,
            media_path=media_path,
        )

        self._start_sms_escalation(
            event_id,
            "intrusion",
            f"RentSecure INTRUSION ALERT: {people_count} unregistered {ppl_word} detected! Reply OK if safe.",
        )

        if self.media is None:
            return

        video_path = self.media.video(tag="intrusion", duration=self.clip_duration)
        if not video_path:
            if ok and event_id is not None:
                self.client.update_event(event_id, details=verify_details or "Video capture failed")
            return

        vid_ok, video_key = self.client.upload_media(str(video_path))
        if vid_ok and ok and event_id is not None:
            final_details = (
                f"{verify_details} · {int(self.clip_duration)}s video attached"
                if verify_details
                else f"{int(self.clip_duration)}s video attached"
            )
            self.client.update_event(event_id, video_url=video_key, details=final_details)
            print("[cloud] 8s intrusion clip uploaded & attached:", video_key)
            try:
                Path(video_path).unlink(missing_ok=True)
            except OSError:
                pass
            if hasattr(self.media, "prune_old"):
                self.media.prune_old(keep=20)
        elif not vid_ok:
            # Queue a follow-up event with the offline clip so evidence is never lost
            self.queue.enqueue(
                "Intrusion",
                "Intrusion video clip",
                details=verify_details or "8s recorded clip",
                video_path=str(video_path),
            )
            print("[cloud] 8s clip queued (offline):", video_path)

    def stop_preview(self, wait: bool = True) -> None:
        """Immediately stop any active cloud face preview/capture and release camera."""
        self._preview_stop.set()
        self._capture_cancel.set()
        if not wait:
            return
        for th in (self._preview_thread, self._capture_thread):
            if th is not None and th.is_alive() and th is not threading.current_thread():
                th.join(timeout=3.0)

    def _capture_snapshot(self, frame=None):
        """Save verification frame (or capture snapshot) and upload if online."""
        if self.media is None:
            return None, None
        snap = self.media.save_frame(frame) if frame is not None else None
        if snap is None:
            self.stop_preview(wait=True)
            if self._firmware is not None and self._firmware._before_camera_open:
                try:
                    self._firmware._before_camera_open()
                except Exception:
                    pass
            snap = self.media.snapshot()
        if not snap:
            return None, None
        ok, object_key = self.client.upload_media(str(snap))
        if ok:
            print("[cloud] snapshot uploaded:", object_key)
            try:
                Path(snap).unlink(missing_ok=True)
            except OSError:
                pass
            return object_key, None
        print("[cloud] snapshot saved locally (offline):", snap)
        return None, str(snap)

    def _start_sms_escalation(self, event_id, alarm_type, message):
        threading.Thread(
            target=self._notify_sms_with_escalation,
            args=(event_id, alarm_type, message),
            daemon=True,
        ).start()

    def _notify_sms_with_escalation(self, event_id, alarm_type, message):
        if self.gsm is None or not self.contacts:
            return
        if alarm_type == "intrusion" and not self.settings.get("intrusion_alerts", True):
            return
        if alarm_type == "voice_sos" and not self.settings.get("voice_sos_alerts", True):
            return

        contacts = list(self.contacts)
        primary = contacts[0]
        try:
            ok, resp = self.gsm.send_sms(primary, message)
            print("[cloud] primary SMS %s -> %s (%s)" % ("sent" if ok else "FAILED", primary, resp))
        except Exception as e:
            print("[cloud] primary SMS error:", e)

        remaining = contacts[1:]
        if not remaining:
            return

        ack_sec = float(self.settings.get("acknowledgment_seconds", 30))
        deadline = time.monotonic() + ack_sec
        while time.monotonic() < deadline and not self._stop.is_set():
            if self._firmware is not None and str(getattr(self._firmware.state, "value", "")) == "home":
                print("[cloud] disarmed during ack window — SMS escalation cancelled")
                return
            if event_id is not None and self.client.is_event_acknowledged(event_id):
                print("[cloud] app acknowledged ('I'm safe') — silencing alarm & cancelling SMS")
                if self._firmware is not None and hasattr(self._firmware, "silence_alarm"):
                    self._firmware.silence_alarm()
                    self.mark_silenced()
                return
            if self.gsm.check_reply_ok():
                print("[cloud] primary replied OK via SMS — silencing alarm & cancelling escalation")
                if self._firmware is not None and hasattr(self._firmware, "silence_alarm"):
                    self._firmware.silence_alarm()
                    self.mark_silenced()
                if event_id is not None:
                    self.client.ack_event(event_id)
                return
            self._stop.wait(2.0)

        if self._stop.is_set():
            return
        try:
            results = self.gsm.send_alert(remaining, message + " (ESCALATED)")
            for number, ok in results:
                print("[cloud] escalated SMS %s -> %s" % ("sent" if ok else "FAILED", number))
        except Exception as e:
            print("[cloud] escalated SMS error:", e)

    def report(
        self,
        event_type,
        title,
        details="",
        image_url=None,
        media_path=None,
        video_url=None,
        video_path=None,
    ):
        ok, body = self.client.send_event(
            event_type, title, details, image_url=image_url, video_url=video_url
        )
        if not ok:
            self.queue.enqueue(
                event_type, title, details, image_url, media_path, video_url, video_path
            )
            print("[cloud] event queued (offline): %s" % title)
            return False, None
        try:
            return True, json.loads(body).get("id")
        except Exception:
            return True, None

    def start(self):
        self._sync_config()
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        threading.Thread(target=self._door_loop, daemon=True).start()
        threading.Thread(target=self._mode_loop, daemon=True).start()
        threading.Thread(target=self._config_loop, daemon=True).start()
        threading.Thread(target=self._flush_loop, daemon=True).start()
        threading.Thread(target=self._ota_loop, daemon=True).start()
        threading.Thread(target=self._face_command_loop, daemon=True).start()
        threading.Thread(target=self._sync_existing_faces, daemon=True).start()
        return self

    def _load_cached_config(self):
        try:
            if CONFIG_CACHE_PATH.exists():
                data = json.loads(CONFIG_CACHE_PATH.read_text(encoding="utf-8"))
                self._apply_config(data, save=False)
        except Exception:
            pass

    def _apply_config(self, data, save=True):
        if not isinstance(data, dict):
            return
        if not self._cli_contacts and isinstance(data.get("contacts"), list):
            self.contacts = [
                c["phone"] for c in data["contacts"] if isinstance(c, dict) and c.get("phone")
            ]
        if isinstance(data.get("settings"), dict):
            self.settings.update(data["settings"])
            if self._firmware is not None:
                self._firmware.buzzer_enabled = bool(self.settings.get("device_sounds", True))
                if hasattr(self._firmware, "set_voice_sos_enabled"):
                    self._firmware.set_voice_sos_enabled(
                        bool(self.settings.get("voice_sos_alerts", True))
                    )
                else:
                    self._firmware.voice_sos_enabled = bool(
                        self.settings.get("voice_sos_alerts", True)
                    )
        if save:
            try:
                CONFIG_CACHE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
            except Exception:
                pass

    def _sync_config(self):
        try:
            cfg = self.client.get_device_config()
            if cfg:
                self._apply_config(cfg, save=True)
        except Exception as e:
            print("[cloud] config sync error:", e)

    def _config_loop(self):
        while not self._stop.is_set():
            self._stop.wait(15.0)
            if self._stop.is_set():
                break
            self._sync_config()

    def _sync_existing_faces(self):
        """Report already-trained faces on disk so the app can list them."""
        from pathlib import Path
        from config import MODELS
        from face_capture import list_registered_faces

        try:
            status, _label, delete_face = self.client.get_face_enrollment()
            if delete_face or status in ("pending", "capturing", "in_progress", "training"):
                return
            faces = list_registered_faces()
            has_model = (
                Path(MODELS.get("face_embeddings", "models/face_embeddings.npz")).exists()
                or Path(MODELS["face_recognizer"]).exists()
            )
            if faces and has_model:
                total = sum(f["image_count"] for f in faces)
                self.client.report_face_status("trained", total, faces=faces)
        except Exception as e:
            print("[cloud] face sync error:", e)

    def _door_loop(self):
        while not self._stop.is_set():
            self._door_signal.wait(timeout=1.0)
            if self._stop.is_set():
                break
            self._door_signal.clear()
            with self._door_lock:
                door_open = self._pending_door
                self._pending_door = None
            if door_open is not None:
                try:
                    self.client.send_door_status(door_open)
                except Exception as e:
                    print("[cloud] door status error:", e)

    def _flush_pending_mode(self) -> bool:
        """Push any pending local mode change to backend before reading remote mode.

        Returns True when no unsynced local mode remains.
        """
        with self._mode_lock:
            pending = self._pending_mode
        if pending is None:
            return True
        try:
            ok, _body = self.client.set_device_mode(pending)
        except Exception as e:
            print("[cloud] mode sync error:", e)
            return False
        if not ok:
            return False
        with self._mode_lock:
            if self._pending_mode == pending:
                self._pending_mode = None
            return self._pending_mode is None

    def _mode_loop(self):
        while not self._stop.is_set():
            self._mode_signal.wait(timeout=1.0)
            if self._stop.is_set():
                break
            self._mode_signal.clear()
            self._flush_pending_mode()

    def _face_command_loop(self):
        train_thread = None
        while not self._stop.is_set():
            wait_sec = 2.0
            try:
                # Never hold camera in face preview while armed / verifying / alarming
                fw_state = getattr(getattr(self._firmware, "state", None), "value", "home")
                if fw_state != "home":
                    if (
                        (self._preview_thread is not None and self._preview_thread.is_alive())
                        or (self._capture_thread is not None and self._capture_thread.is_alive())
                    ):
                        print("[cloud] stopping face preview/capture because device is armed (%s)" % fw_state)
                        self.stop_preview(wait=True)
                    self._stop.wait(1.5)
                    continue

                status, label, delete_face = self.client.get_face_enrollment()
                if delete_face and (train_thread is None or not train_thread.is_alive()):
                    print("[cloud] deleting registered face:", delete_face)
                    self._run_delete_face(delete_face)
                    wait_sec = 0.5
                    self._stop.wait(wait_sec)
                    continue
                if status == "pending":
                    wait_sec = 0.4
                    self._capture_cancel.set()
                    if self._preview_thread is None or not self._preview_thread.is_alive():
                        print("[cloud] face preview requested")
                        self._preview_stop.clear()
                        self._preview_thread = threading.Thread(
                            target=self._preview_loop, daemon=True
                        )
                        self._preview_thread.start()
                elif status == "capturing":
                    wait_sec = 0.6
                    self._preview_stop.set()
                    if self._preview_thread is not None and self._preview_thread.is_alive():
                        self._preview_thread.join(timeout=2.0)
                    if self._capture_thread is None or not self._capture_thread.is_alive():
                        print("[cloud] face collection requested")
                        self._capture_cancel.clear()
                        self.client.report_face_status("in_progress", 0)
                        self._capture_thread = threading.Thread(
                            target=self._run_capture, daemon=True
                        )
                        self._capture_thread.start()
                elif status == "in_progress":
                    wait_sec = 0.6
                elif status == "training":
                    wait_sec = 0.6
                    self._preview_stop.set()
                    if train_thread is None or not train_thread.is_alive():
                        print("[cloud] face training requested for:", label or "owner")
                        train_thread = threading.Thread(
                            target=self._run_training,
                            args=(label or "owner",),
                            daemon=True,
                        )
                        train_thread.start()
                else:
                    self._preview_stop.set()
                    if status in ("not_enrolled", "failed", "trained"):
                        self._capture_cancel.set()
            except Exception as e:
                print("[cloud] face command error:", e)
            self._stop.wait(wait_sec)

    def _set_voice_paused(self, paused: bool) -> None:
        if self._firmware is None or self._firmware.voice is None:
            return
        if not paused and not getattr(self._firmware, "voice_sos_enabled", True):
            return
        fn = "pause" if paused else "resume"
        if hasattr(self._firmware.voice, fn):
            getattr(self._firmware.voice, fn)()

    def _preview_loop(self):
        from face_capture import PreviewStreamer, list_registered_faces
        from config import MODELS

        self._set_voice_paused(True)
        deadline = time.monotonic() + 90.0  # auto-release camera if user forgets preview open
        timed_out = False
        try:
            streamer = PreviewStreamer(width=320, height=240, quality=42)
            try:
                while not self._stop.is_set() and not self._preview_stop.is_set():
                    if time.monotonic() >= deadline:
                        timed_out = True
                        break
                    fw_state = getattr(getattr(self._firmware, "state", None), "value", "home")
                    if fw_state != "home":
                        break
                    t0 = time.monotonic()
                    raw = streamer.frame_bytes()
                    if raw:
                        self.client.upload_face_preview_bytes(raw)
                    elapsed = time.monotonic() - t0
                    if elapsed < 0.065:
                        self._preview_stop.wait(0.065 - elapsed)
            finally:
                streamer.close()
            if timed_out and not self._preview_stop.is_set():
                # Clear stale 'pending' status on backend so preview doesn't reopen forever
                faces = list_registered_faces()
                has_model = (
                    Path(MODELS.get("face_embeddings", "models/face_embeddings.npz")).exists()
                    or Path(MODELS["face_recognizer"]).exists()
                )
                total = sum(f["image_count"] for f in faces)
                self.client.report_face_status(
                    "trained" if (has_model and faces) else "not_enrolled",
                    total,
                    faces=faces,
                )
                print("[cloud] face preview timed out after 90s — released camera")
        except Exception as e:
            print("[cloud] preview error:", e)
        finally:
            self._set_voice_paused(False)

    def _run_capture(self):
        from face_capture import DEFAULT_CAPTURE_COUNT, capture_faces

        self._set_voice_paused(True)
        try:
            captured = capture_faces(
                name=None,
                count=DEFAULT_CAPTURE_COUNT,
                interval=0.25,
                max_duration=35.0,
                preview_cb=lambda raw: self.client.upload_face_preview_bytes(raw),
                progress_cb=lambda n: self.client.report_face_status("in_progress", n),
                cancel_check=lambda: self._stop.is_set() or self._capture_cancel.is_set(),
                preview_interval=0.065,
                raw_preview=True,
            )
            if self._capture_cancel.is_set() or self._stop.is_set():
                print("[cloud] face capture cancelled (%d captured)" % captured)
                return
            if captured < 10:
                self.client.report_face_status("failed", captured)
                print("[cloud] face capture failed: only %d captured" % captured)
            else:
                self.client.report_face_status("collected", captured)
                print("[cloud] face capture complete (%d captured); awaiting name" % captured)
        except Exception as e:
            self.client.report_face_status("failed")
            print("[cloud] face capture error:", e)
        finally:
            self._set_voice_paused(False)

    def _run_training(self, name="owner"):
        from face_capture import finalize_enrollment, list_registered_faces

        try:
            ok, msg, count = finalize_enrollment(name=name)
            if ok and self._firmware is not None:
                self._firmware.reload_face_model()
            faces = list_registered_faces() if ok else None
            self.client.report_face_status(
                "trained" if ok else "failed", count, faces=faces
            )
            print("[cloud] face training:", msg)
        except Exception as e:
            self.client.report_face_status("failed")
            print("[cloud] face training error:", e)

    def _run_delete_face(self, name):
        from face_capture import delete_registered_face

        try:
            has_model, faces, count = delete_registered_face(name)
            if self._firmware is not None:
                self._firmware.reload_face_model()
            self.client.report_face_status(
                "trained" if has_model else "not_enrolled",
                count,
                faces=faces,
                cleared_delete=True,
            )
            print("[cloud] deleted face %s (%d remaining)" % (name, len(faces)))
        except Exception as e:
            print("[cloud] delete face error:", e)

    def _ota_loop(self):
        from ota import OtaUpdater, current_version

        updater = OtaUpdater(self.client)
        while not self._stop.is_set():
            try:
                meta = updater.check()
                if meta and meta[0] != current_version():
                    print(
                        "[cloud] firmware update: %s -> %s"
                        % (current_version(), meta[0])
                    )
                    updated, msg = updater.update()
                    print("[cloud] OTA:", msg)
                    if updated:
                        updater.restart()
            except Exception as e:
                print("[cloud] OTA error:", e)
            self._stop.wait(3600)  # check hourly

    def mark_silenced(self):
        """Notify the next heartbeat to clear any backend silence/alarm flag."""
        self._pending_silenced = True
        self._hb_signal.set()

    def _heartbeat_loop(self):
        while not self._stop.is_set():
            try:
                mode_synced = self._flush_pending_mode()
                door_open = (
                    self._firmware.door_open if self._firmware is not None else None
                )
                alarm_active = (
                    bool(getattr(self._firmware, "alarm_active", False))
                    if self._firmware is not None
                    else None
                )
                silenced = self._pending_silenced
                ok, body = self.client.heartbeat(
                    self.firmware,
                    door_open=door_open,
                    alarm_active=alarm_active,
                    silenced=silenced,
                )
                if ok:
                    if silenced:
                        self._pending_silenced = False
                    mark_paired(True)
                    with self._mode_lock:
                        has_pending = self._pending_mode is not None
                    if self._firmware is not None and mode_synced and not has_pending:
                        self._apply_mode(body)
            except Exception as e:
                print("[cloud] heartbeat error:", e)
            in_alarm = (
                bool(getattr(self._firmware, "alarm_active", False))
                if self._firmware is not None
                else False
            )
            wait_s = 2.0 if in_alarm else self.heartbeat_interval
            self._hb_signal.wait(timeout=wait_s)
            self._hb_signal.clear()

    def reload_after_reset(self, new_identity):
        """Point CloudSync at a freshly provisioned identity after factory reset."""
        self.client = BackendClient.from_identity(
            new_identity, base_url=self.client.base_url
        )
        self.queue.client = self.client
        self.contacts = list(self._cli_contacts)
        self.settings = {
            "intrusion_alerts": True,
            "voice_sos_alerts": True,
            "device_sounds": True,
            "snapshot_alerts": True,
            "acknowledgment_seconds": 30,
        }
        if self._firmware is not None:
            self._firmware.buzzer_enabled = True

    def _apply_mode(self, body):
        try:
            data = json.loads(body)
        except Exception:
            return
        if data.get("silence_alarm") and hasattr(self._firmware, "silence_alarm"):
            self._firmware.silence_alarm()
            self._pending_silenced = True
            self._hb_signal.set()
        mode = data.get("mode")
        if mode == "Away":
            self._firmware.arm()
        elif mode == "Home":
            self._firmware.disarm()

    def _flush_loop(self):
        while not self._stop.is_set():
            try:
                sent, remaining = self.queue.flush()
                if sent:
                    print(
                        "[cloud] flushed %d event(s), %d remaining"
                        % (sent, remaining)
                    )
            except Exception as e:
                print("[cloud] flush error:", e)
            self._stop.wait(self.flush_interval)

    def stop(self):
        self._preview_stop.set()
        self._stop.set()
        self._door_signal.set()
        self._mode_signal.set()
        self._hb_signal.set()
        if self.gsm is not None:
            try:
                self.gsm.close()
            except Exception:
                pass

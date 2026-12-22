#!/usr/bin/env python3
"""Cloud sync — heartbeat, door status, fast preview, 8s intrusion clip, offline queue."""

import json
import threading
import time

from backend_client import BackendClient
from device_identity import load_identity
from offline_queue import OfflineQueue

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
        heartbeat_interval=30.0,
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
        self.contacts = list(contacts or [])
        self.media = media
        self._firmware = None
        self._stop = threading.Event()
        self._preview_stop = threading.Event()
        self._capture_cancel = threading.Event()
        self._door_lock = threading.Lock()
        self._pending_door = None
        self._door_signal = threading.Event()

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

        def on_alarm(state):
            threading.Thread(
                target=self._handle_alarm, args=(state or {},), daemon=True
            ).start()

        firmware._on_event = on_event
        firmware._on_alarm = on_alarm
        firmware._on_door_change = on_door_change
        self._firmware = firmware
        return self

    def _handle_alarm(self, state):
        """Send SMS + snapshot immediately, then record and attach an 8s video clip."""
        self._notify_sms()

        alarm_type = state.get("type", "intrusion")
        verify_details = state.get("details", "")
        frame = state.get("frame")

        image_url, media_path = self._capture_snapshot(frame)

        if alarm_type == "voice_sos":
            self.report(
                "Voice SOS",
                "Voice SOS triggered",
                details=verify_details,
                image_url=image_url,
                media_path=media_path,
            )
            return

        recording_note = (
            f"{verify_details} · recording {int(self.clip_duration)}s clip…"
            if self.media is not None and verify_details
            else (
                f"Recording {int(self.clip_duration)}s clip…"
                if self.media is not None
                else verify_details
            )
        )
        ok, event_id = self.report(
            "Intrusion",
            "Unregistered person detected",
            details=recording_note,
            image_url=image_url,
            media_path=media_path,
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
        elif not vid_ok:
            # Queue a follow-up event with the offline clip so evidence is never lost
            self.queue.enqueue(
                "Intrusion",
                "Intrusion video clip",
                details=verify_details or "8s recorded clip",
                video_path=str(video_path),
            )
            print("[cloud] 8s clip queued (offline):", video_path)

    def _capture_snapshot(self, frame=None):
        """Save verification frame (or capture snapshot) and upload if online."""
        if self.media is None:
            return None, None
        snap = self.media.save_frame(frame) if frame is not None else None
        if snap is None:
            snap = self.media.snapshot()
        if not snap:
            return None, None
        ok, object_key = self.client.upload_media(str(snap))
        if ok:
            print("[cloud] snapshot uploaded:", object_key)
            return object_key, None
        print("[cloud] snapshot saved locally (offline):", snap)
        return None, str(snap)

    def _notify_sms(self):
        if self.gsm is None or not self.contacts:
            return
        try:
            results = self.gsm.send_alert(
                self.contacts, "RentSecure: Intrusion detected!"
            )
            for number, ok in results:
                print("[cloud] SMS %s -> %s" % ("sent" if ok else "FAILED", number))
        except Exception as e:
            print("[cloud] SMS error:", e)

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
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        threading.Thread(target=self._door_loop, daemon=True).start()
        threading.Thread(target=self._flush_loop, daemon=True).start()
        threading.Thread(target=self._ota_loop, daemon=True).start()
        threading.Thread(target=self._face_command_loop, daemon=True).start()
        threading.Thread(target=self._sync_existing_faces, daemon=True).start()
        return self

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
            if faces and Path(MODELS["face_recognizer"]).exists():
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

    def _face_command_loop(self):
        preview_thread = None
        capture_thread = None
        train_thread = None
        while not self._stop.is_set():
            wait_sec = 2.0
            try:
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
                    if preview_thread is None or not preview_thread.is_alive():
                        print("[cloud] face preview requested")
                        self._preview_stop.clear()
                        preview_thread = threading.Thread(
                            target=self._preview_loop, daemon=True
                        )
                        preview_thread.start()
                elif status == "capturing":
                    wait_sec = 0.6
                    self._preview_stop.set()
                    if preview_thread is not None and preview_thread.is_alive():
                        preview_thread.join(timeout=2.0)
                    if capture_thread is None or not capture_thread.is_alive():
                        print("[cloud] face collection requested")
                        self._capture_cancel.clear()
                        self.client.report_face_status("in_progress", 0)
                        capture_thread = threading.Thread(
                            target=self._run_capture, daemon=True
                        )
                        capture_thread.start()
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

    def _preview_loop(self):
        from face_capture import PreviewStreamer

        try:
            streamer = PreviewStreamer(width=320, height=240, quality=50)
            try:
                while not self._stop.is_set() and not self._preview_stop.is_set():
                    t0 = time.monotonic()
                    raw = streamer.frame_bytes()
                    if raw:
                        self.client.upload_face_preview_bytes(raw)
                    elapsed = time.monotonic() - t0
                    if elapsed < 0.12:
                        self._preview_stop.wait(0.12 - elapsed)
            finally:
                streamer.close()
        except Exception as e:
            print("[cloud] preview error:", e)

    def _run_capture(self):
        from face_capture import DEFAULT_CAPTURE_COUNT, capture_faces

        try:
            captured = capture_faces(
                name=None,
                count=DEFAULT_CAPTURE_COUNT,
                interval=0.25,
                max_duration=35.0,
                preview_cb=lambda raw: self.client.upload_face_preview_bytes(raw),
                progress_cb=lambda n: self.client.report_face_status("in_progress", n),
                cancel_check=lambda: self._stop.is_set() or self._capture_cancel.is_set(),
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

    def _heartbeat_loop(self):
        while not self._stop.is_set():
            try:
                door_open = (
                    self._firmware.door_open if self._firmware is not None else None
                )
                ok, body = self.client.heartbeat(self.firmware, door_open=door_open)
                if ok and self._firmware is not None:
                    self._apply_mode(body)
            except Exception as e:
                print("[cloud] heartbeat error:", e)
            self._stop.wait(self.heartbeat_interval)

    def _apply_mode(self, body):
        try:
            mode = json.loads(body).get("mode")
        except Exception:
            return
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
        if self.gsm is not None:
            try:
                self.gsm.close()
            except Exception:
                pass

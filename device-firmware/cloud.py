#!/usr/bin/env python3
"""Cloud sync — heartbeat + event upload + offline queue, wired to the firmware.

Optionally also handles the alarm response (snapshot/video capture + SMS) when
a GSM module, emergency contacts, and a media capture are provided.
"""

import threading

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
        self.gsm = gsm
        self.contacts = list(contacts or [])
        self.media = media
        self._firmware = None
        self._stop = threading.Event()

    def attach(self, firmware):
        """Wire cloud sync into a Firmware instance (sets its event hooks)."""

        def on_event(event_type, details):
            backend_type = EVENT_TYPE_MAP.get(event_type, "Device Status")
            title = str(details) if details else event_type
            self.report(backend_type, title)

        def on_alarm(state):
            image_url, media_path = self._capture_evidence()
            if state and state.get("type") == "voice_sos":
                self.report(
                    "Voice SOS",
                    "Voice SOS triggered",
                    image_url=image_url,
                    media_path=media_path,
                )
            else:
                self.report(
                    "Intrusion",
                    "Unregistered person detected",
                    image_url=image_url,
                    media_path=media_path,
                )
            self._notify_sms()

        firmware._on_event = on_event
        firmware._on_alarm = on_alarm
        self._firmware = firmware
        return self

    def _capture_evidence(self):
        """Capture a snapshot, upload if online. Returns (image_url, media_path)."""
        if self.media is None:
            return None, None
        snap = self.media.snapshot()
        if not snap:
            return None, None
        ok, object_key = self.client.upload_media(str(snap))
        if ok:
            print("[cloud] snapshot uploaded: %s" % object_key)
            return object_key, None
        print("[cloud] snapshot saved locally (offline): %s" % snap)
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

    def report(self, event_type, title, details="", image_url=None, media_path=None):
        ok, _body = self.client.send_event(event_type, title, details, image_url)
        if not ok:
            self.queue.enqueue(event_type, title, details, image_url, media_path)
            print("[cloud] event queued (offline): %s" % title)
        return ok

    def start(self):
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        threading.Thread(target=self._flush_loop, daemon=True).start()
        threading.Thread(target=self._ota_loop, daemon=True).start()
        threading.Thread(target=self._face_command_loop, daemon=True).start()
        return self

    def _face_command_loop(self):
        preview_thread = None
        while not self._stop.is_set():
            try:
                status = self.client.get_face_status()
                if status == "pending" and (preview_thread is None or not preview_thread.is_alive()):
                    print("[cloud] face preview requested")
                    preview_thread = threading.Thread(target=self._preview_loop, daemon=True)
                    preview_thread.start()
                elif status == "capturing":
                    print("[cloud] face collection requested")
                    self.client.report_face_status("in_progress")
                    threading.Thread(target=self._run_enrollment, daemon=True).start()
            except Exception as e:
                print("[cloud] face command error:", e)
            self._stop.wait(2.0)

    def _preview_loop(self):
        from face_capture import PreviewStreamer

        try:
            streamer = PreviewStreamer()
            try:
                while not self._stop.is_set():
                    if self.client.get_face_status() != "pending":
                        break
                    frame = streamer.frame()
                    if frame:
                        self.client.upload_face_preview(frame)
                    self._stop.wait(1.0)
            finally:
                streamer.close()
        except Exception as e:
            print("[cloud] preview error:", e)

    def _run_enrollment(self):
        from face_capture import run_enrollment

        try:
            ok, msg, count = run_enrollment(
                count=100,
                interval=1.0,
                preview_cb=lambda frame: self.client.upload_face_preview(frame),
            )
            self.client.report_face_status("trained" if ok else "failed", count)
            print("[cloud] face enrollment:", msg)
        except Exception as e:
            self.client.report_face_status("failed")
            print("[cloud] face enrollment error:", e)

    def _ota_loop(self):
        from ota import OtaUpdater, current_version
        updater = OtaUpdater(self.client)
        while not self._stop.is_set():
            try:
                meta = updater.check()
                if meta and meta[0] != current_version():
                    print("[cloud] firmware update: %s -> %s" % (current_version(), meta[0]))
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
                ok, body = self.client.heartbeat(self.firmware)
                if ok and self._firmware is not None:
                    self._apply_mode(body)
            except Exception as e:
                print("[cloud] heartbeat error:", e)
            self._stop.wait(self.heartbeat_interval)

    def _apply_mode(self, body):
        import json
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
                    print("[cloud] flushed %d event(s), %d remaining" % (sent, remaining))
            except Exception as e:
                print("[cloud] flush error:", e)
            self._stop.wait(self.flush_interval)

    def stop(self):
        self._stop.set()
        if self.gsm is not None:
            try:
                self.gsm.close()
            except Exception:
                pass

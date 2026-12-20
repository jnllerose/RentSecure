#!/usr/bin/env python3
"""Cloud sync — heartbeat + event upload + offline queue, wired to the firmware."""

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
        self._stop = threading.Event()

    def attach(self, firmware):
        """Wire cloud sync into a Firmware instance (sets its event hooks)."""

        def on_event(event_type, details):
            backend_type = EVENT_TYPE_MAP.get(event_type, "Device Status")
            title = str(details) if details else event_type
            self.report(backend_type, title)

        def on_alarm(state):
            self.report("Intrusion", "Unregistered person detected")

        firmware._on_event = on_event
        firmware._on_alarm = on_alarm
        return self

    def report(self, event_type, title, details="", image_url=None):
        ok, _body = self.client.send_event(event_type, title, details, image_url)
        if not ok:
            self.queue.enqueue(event_type, title, details, image_url)
            print("[cloud] event queued (offline): %s" % title)
        return ok

    def start(self):
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        threading.Thread(target=self._flush_loop, daemon=True).start()
        return self

    def _heartbeat_loop(self):
        while not self._stop.is_set():
            try:
                ok, body = self.client.heartbeat(self.firmware)
                # TODO: parse body and apply the backend's desired mode (arm/disarm).
            except Exception as e:
                print("[cloud] heartbeat error:", e)
            self._stop.wait(self.heartbeat_interval)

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

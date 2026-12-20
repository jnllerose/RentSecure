#!/usr/bin/env python3
"""Backend client — heartbeat + event upload using the device credentials.

Uses only the standard library (urllib) so the Pi firmware has no extra deps.
"""

import json
import os
import urllib.error
import urllib.request


class BackendClient:
    def __init__(self, base_url=None, device_id=None, secret=None):
        self.base_url = (
            base_url or os.environ.get("API_BASE_URL") or "http://localhost:8000"
        ).rstrip("/")
        self.device_id = device_id
        self.secret = secret

    @classmethod
    def from_identity(cls, identity, base_url=None):
        return cls(
            base_url=base_url,
            device_id=identity["device_id"],
            secret=identity["secret"],
        )

    def _post(self, path, payload, timeout=10.0):
        url = self.base_url + path
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode(), method="POST"
        )
        req.add_header("Content-Type", "application/json")
        if self.device_id:
            req.add_header("X-Device-Id", self.device_id)
        if self.secret:
            req.add_header("X-Device-Key", self.secret)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")
        except Exception as e:
            return None, str(e)

    def heartbeat(self, firmware="1.0.0"):
        """Check in; returns (ok, body). body may carry the backend's desired mode."""
        status, body = self._post("/api/device/heartbeat", {"firmware": firmware})
        return status == 200, body

    def send_event(self, event_type, title, details="", image_url=None):
        """Report an event (Intrusion / Voice SOS / Device Status)."""
        payload = {"type": event_type, "title": title, "details": details}
        if image_url:
            payload["image_url"] = image_url
        status, body = self._post("/api/device/events", payload)
        return status == 201, body

    def _get(self, path, timeout=10.0):
        url = self.base_url + path
        req = urllib.request.Request(url, method="GET")
        if self.device_id:
            req.add_header("X-Device-Id", self.device_id)
        if self.secret:
            req.add_header("X-Device-Key", self.secret)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")
        except Exception as e:
            return None, str(e)

    def get_firmware(self):
        """Return (version, url, sha256) or None if no update is available."""
        status, body = self._get("/api/device/firmware")
        if status != 200:
            return None
        try:
            data = json.loads(body)
            return data.get("version"), data.get("url"), data.get("sha256")
        except Exception:
            return None

#!/usr/bin/env python3
"""Backend client — heartbeat + event upload using the device credentials.

Uses only the standard library (urllib) so the Pi firmware has no extra deps.
"""

import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path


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

    def upload_face_image(self, image_path, name):
        """Upload one captured face JPEG for enrollment. Returns (ok, body)."""
        p = Path(image_path)
        try:
            data = base64.b64encode(p.read_bytes()).decode("ascii")
        except OSError as e:
            return False, str(e)
        payload = {"name": name, "filename": p.name, "data": data}
        status, body = self._post("/api/device/face-images", payload, timeout=30.0)
        return status == 201, body

    def download_face_model(self, model_path, labels_path):
        """Download the trained LBPH model + labels. Returns (ok, error)."""
        status, body = self._get("/api/device/face-model", timeout=30.0)
        if status != 200:
            return False, body
        try:
            data = json.loads(body)
            Path(model_path).write_text(data["model"], encoding="utf-8")
            Path(labels_path).write_text(data["labels"], encoding="utf-8")
            return True, None
        except (OSError, KeyError, ValueError) as e:
            return False, str(e)

    def report_face_status(self, status, image_count=None):
        """Report on-device face-model training status. Returns (ok, body)."""
        payload = {"status": status}
        if image_count is not None:
            payload["image_count"] = image_count
        s, body = self._post("/api/device/face-status", payload)
        return s == 200, body

    def get_face_status(self):
        """Return the device's current face_status (or None)."""
        s, body = self._get("/api/device/face-status")
        if s != 200:
            return None
        try:
            return json.loads(body).get("status")
        except Exception:
            return None

    def upload_face_preview(self, frame_b64):
        """Send a downscaled preview frame to the backend. Returns (ok, body)."""
        s, body = self._post("/api/device/face-preview", {"frame": frame_b64})
        return s == 200, body

    def upload_media(self, file_path, content_type="image/jpeg"):
        """Upload a snapshot/video to S3 via a presigned URL. Returns (ok, object_key)."""
        p = Path(file_path)
        if not p.exists():
            return False, None
        presign_status, presign_body = self._post(
            "/api/device/media/presign",
            {"filename": p.name, "content_type": content_type},
        )
        if presign_status != 200:
            return False, None
        try:
            data = json.loads(presign_body)
            url = data["url"]
            object_key = data["object_key"]
        except (KeyError, ValueError):
            return False, None
        try:
            req = urllib.request.Request(url, data=p.read_bytes(), method="PUT")
            req.add_header("Content-Type", content_type)
            with urllib.request.urlopen(req, timeout=60.0) as resp:
                if resp.status not in (200, 201, 204):
                    return False, None
        except Exception:
            return False, None
        return True, object_key

    def send_events_batch(self, events):
        """Upload a batch of buffered events. Returns (ok, body)."""
        s, body = self._post("/api/device/events/batch", {"events": events}, timeout=30.0)
        return s == 201, body

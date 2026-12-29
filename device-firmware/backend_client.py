#!/usr/bin/env python3
"""Backend client — heartbeat, door status, event/media upload, and fast preview.

Uses only the standard library (urllib + http.client) so the Pi firmware has
no extra dependencies.
"""

import base64
import http.client
import json
import mimetypes
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class BackendClient:
    def __init__(self, base_url=None, device_id=None, secret=None):
        self.base_url = (
            base_url or os.environ.get("API_BASE_URL") or "http://localhost:8000"
        ).rstrip("/")
        self.device_id = device_id
        self.secret = secret
        self._preview_lock = threading.Lock()
        self._preview_conn = None
        self._preview_raw_supported = True

    @classmethod
    def from_identity(cls, identity, base_url=None):
        return cls(
            base_url=base_url,
            device_id=identity["device_id"],
            secret=identity["secret"],
        )

    def _auth_headers(self):
        headers = {}
        if self.device_id:
            headers["X-Device-Id"] = self.device_id
        if self.secret:
            headers["X-Device-Key"] = self.secret
        return headers

    def _request_json(self, method, path, payload=None, timeout=10.0):
        url = self.base_url + path
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(url, data=data, method=method)
        if payload is not None:
            req.add_header("Content-Type", "application/json")
        for k, v in self._auth_headers().items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")
        except Exception as e:
            return None, str(e)

    def _post(self, path, payload, timeout=10.0):
        return self._request_json("POST", path, payload, timeout=timeout)

    def _patch(self, path, payload, timeout=10.0):
        return self._request_json("PATCH", path, payload, timeout=timeout)

    def _get(self, path, timeout=10.0):
        return self._request_json("GET", path, None, timeout=timeout)

    def _post_keepalive(self, path, body_bytes, content_type, timeout=5.0):
        """Reuse a persistent HTTP(S) connection for low-latency frame streaming."""
        parsed = urllib.parse.urlsplit(self.base_url)
        base_path = parsed.path.rstrip("/")
        full_path = base_path + path
        headers = {
            "Content-Type": content_type,
            "Content-Length": str(len(body_bytes)),
            "Connection": "keep-alive",
            **self._auth_headers(),
        }

        with self._preview_lock:
            for attempt in range(2):
                try:
                    if self._preview_conn is None:
                        if parsed.scheme == "https":
                            self._preview_conn = http.client.HTTPSConnection(
                                parsed.netloc, timeout=timeout
                            )
                        else:
                            self._preview_conn = http.client.HTTPConnection(
                                parsed.netloc, timeout=timeout
                            )
                    self._preview_conn.request("POST", full_path, body=body_bytes, headers=headers)
                    resp = self._preview_conn.getresponse()
                    data = resp.read().decode(errors="replace")
                    return resp.status, data
                except Exception as e:
                    try:
                        if self._preview_conn is not None:
                            self._preview_conn.close()
                    except Exception:
                        pass
                    self._preview_conn = None
                    if attempt == 1:
                        return None, str(e)
        return None, "connection failed"

    def heartbeat(self, firmware="1.0.0", door_open=None, alarm_active=None, silenced=False):
        """Check in; returns (ok, body). body carries desired mode & silence flag."""
        payload = {"firmware": firmware}
        if door_open is not None:
            payload["door_open"] = bool(door_open)
        if alarm_active is not None:
            payload["alarm_active"] = bool(alarm_active)
        if silenced:
            payload["silenced"] = True
        status, body = self._post("/api/device/heartbeat", payload)
        return status == 200, body

    def send_door_status(self, door_open):
        """Immediately report a door open/close transition."""
        status, body = self._post("/api/device/door", {"door_open": bool(door_open)})
        return status == 200, body

    def set_device_mode(self, mode):
        """Push a local mode change (e.g. owner auto-disarm or BLE toggle) to backend."""
        status, body = self._post("/api/device/mode", {"mode": mode})
        return status == 200, body

    def send_event(self, event_type, title, details="", image_url=None, video_url=None):
        """Report an event (Intrusion / Voice SOS / Device Status)."""
        payload = {"type": event_type, "title": title, "details": details}
        if image_url:
            payload["image_url"] = image_url
        if video_url:
            payload["video_url"] = video_url
        status, body = self._post("/api/device/events", payload)
        return status == 201, body

    def update_event(self, event_id, details=None, image_url=None, video_url=None):
        """Attach recorded media or updated details to an existing event."""
        payload = {}
        if details is not None:
            payload["details"] = details
        if image_url is not None:
            payload["image_url"] = image_url
        if video_url is not None:
            payload["video_url"] = video_url
        status, body = self._patch(f"/api/device/events/{int(event_id)}", payload)
        return status == 200, body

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

    def report_face_status(self, status, image_count=None, faces=None, cleared_delete=False):
        """Report on-device face-model training status. Returns (ok, body)."""
        payload = {"status": status}
        if image_count is not None:
            payload["image_count"] = image_count
        if faces is not None:
            payload["faces"] = faces
        if cleared_delete:
            payload["cleared_delete"] = True
        s, body = self._post("/api/device/face-status", payload)
        return s == 200, body

    def get_face_enrollment(self):
        """Return (status, label, delete_face) for the device's face enrollment state."""
        s, body = self._get("/api/device/face-status")
        if s != 200:
            return None, None, None
        try:
            data = json.loads(body)
            return data.get("status"), data.get("label"), data.get("delete_face")
        except Exception:
            return None, None, None

    def get_face_status(self):
        """Return the device's current face_status (or None)."""
        status, _label, _delete = self.get_face_enrollment()
        return status

    def upload_face_preview(self, frame_b64):
        """Send a base64 preview frame to the backend. Returns (ok, body)."""
        s, body = self._post("/api/device/face-preview", {"frame": frame_b64})
        return s == 200, body

    def upload_face_preview_bytes(self, jpeg_bytes):
        """Send raw JPEG bytes over a persistent keep-alive connection."""
        if self._preview_raw_supported:
            s, body = self._post_keepalive(
                "/api/device/face-preview", jpeg_bytes, "image/jpeg", timeout=5.0
            )
            if s not in (415, 422):
                return s == 200, body
            self._preview_raw_supported = False

        payload = json.dumps({"frame": base64.b64encode(jpeg_bytes).decode("ascii")}).encode()
        s, body = self._post_keepalive(
            "/api/device/face-preview", payload, "application/json", timeout=5.0
        )
        return s == 200, body

    def upload_media(self, file_path, content_type=None):
        """Upload a snapshot/video to S3 (or backend local storage fallback).

        Returns (ok, object_key).
        """
        p = Path(file_path)
        if not p.exists():
            return False, None
        if content_type is None:
            ext = p.suffix.lower()
            if ext == ".mp4":
                content_type = "video/mp4"
            elif ext == ".h264":
                content_type = "video/h264"
            elif ext in (".jpg", ".jpeg"):
                content_type = "image/jpeg"
            else:
                guessed, _ = mimetypes.guess_type(str(p))
                content_type = guessed or "application/octet-stream"

        raw_bytes = p.read_bytes()
        presign_status, presign_body = self._post(
            "/api/device/media/presign",
            {"filename": p.name, "content_type": content_type},
        )
        if presign_status == 200:
            try:
                data = json.loads(presign_body)
                url = data["url"]
                object_key = data["object_key"]
                req = urllib.request.Request(url, data=raw_bytes, method="PUT")
                req.add_header("Content-Type", content_type)
                with urllib.request.urlopen(req, timeout=60.0) as resp:
                    if resp.status in (200, 201, 204):
                        return True, object_key
            except Exception:
                return False, None
            return False, None

        # Fallback: direct upload to backend local media storage when S3 is disabled (503).
        if presign_status == 503:
            qs = urllib.parse.urlencode({"filename": p.name})
            url = f"{self.base_url}/api/device/media/upload?{qs}"
            req = urllib.request.Request(url, data=raw_bytes, method="POST")
            req.add_header("Content-Type", content_type)
            for k, v in self._auth_headers().items():
                req.add_header(k, v)
            try:
                with urllib.request.urlopen(req, timeout=60.0) as resp:
                    if resp.status == 201:
                        data = json.loads(resp.read().decode())
                        return True, data.get("object_key")
            except Exception:
                return False, None

        return False, None

    def send_events_batch(self, events):
        """Upload a batch of buffered events. Returns (ok, body)."""
        s, body = self._post("/api/device/events/batch", {"events": events}, timeout=30.0)
        return s == 201, body

    def get_device_config(self):
        """Fetch synced emergency contacts + alert settings from the backend."""
        s, body = self._get("/api/device/config", timeout=10.0)
        if s != 200:
            return None
        try:
            return json.loads(body)
        except Exception:
            return None

    def is_event_acknowledged(self, event_id):
        """Return True if the event was acknowledged ('I'm safe') in the app."""
        if event_id is None:
            return False
        s, body = self._get(f"/api/device/events/{int(event_id)}", timeout=5.0)
        if s != 200:
            return False
        try:
            return bool(json.loads(body).get("acknowledged_at"))
        except Exception:
            return False

    def ack_event(self, event_id):
        """Mark an event acknowledged after an 'OK' GSM SMS reply."""
        if event_id is None:
            return False
        s, _body = self._post(f"/api/device/events/{int(event_id)}/ack", {}, timeout=5.0)
        return s == 200

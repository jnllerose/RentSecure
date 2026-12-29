#!/usr/bin/env python3
"""BLE GATT protocol, chunk framing, and HMAC challenge-response commands."""

import hashlib
import hmac
import json
import secrets
import threading
import time

SERVICE_UUID = "7a6c0001-4b8e-4c9a-9f12-72656e747365"
CHAR_STATUS_UUID = "7a6c0002-4b8e-4c9a-9f12-72656e747365"
CHAR_PAIR_UUID = "7a6c0003-4b8e-4c9a-9f12-72656e747365"
CHAR_CONTROL_UUID = "7a6c0004-4b8e-4c9a-9f12-72656e747365"
CHAR_RESPONSE_UUID = "7a6c0005-4b8e-4c9a-9f12-72656e747365"

# Commands allowed before the device is paired to an owner
UNPAIRED_COMMANDS = {
    "ping",
    "get_challenge",
    "claim",
    "wifi_scan",
    "wifi_connect",
    "start_lan_preview",
    "stop_lan_preview",
}

DEFAULT_LOCAL_PORT = 8081


def encode_chunks(payload_bytes: bytes, max_payload: int = 180) -> list[bytes]:
    """Split payload into [seq_idx, total_chunks, ...data] frames for BLE GATT."""
    if not payload_bytes:
        return [bytes([0, 1])]
    step = max(16, int(max_payload))
    parts = [payload_bytes[i:i + step] for i in range(0, len(payload_bytes), step)]
    total = len(parts)
    if total > 255:
        raise ValueError("Payload too large for BLE chunk framing (%d chunks)" % total)
    return [bytes([idx, total]) + chunk for idx, chunk in enumerate(parts)]


class ChunkAssembler:
    """Reassemble framed BLE write packets into a complete UTF-8 JSON dict."""

    def __init__(self):
        self._buf: dict[int, bytes] = {}
        self._total: int | None = None

    def feed(self, packet: bytes) -> bytes | None:
        if not packet:
            return None
        # Support unframed single-packet JSON (starts with '{') for simple clients
        if packet[:1] == b"{":
            self.reset()
            return packet
        if len(packet) < 2:
            return None
        seq, total = packet[0], packet[1]
        if total == 0 or seq >= total:
            self.reset()
            return None
        if self._total != total:
            self._buf = {}
            self._total = total
        self._buf[seq] = packet[2:]
        if len(self._buf) == total:
            assembled = b"".join(self._buf[i] for i in range(total))
            self.reset()
            return assembled
        return None

    def reset(self):
        self._buf = {}
        self._total = None


def sign_command(secret: str, nonce: str, cmd: str) -> str:
    msg = f"{nonce}:{cmd}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


class BleCommandHandler:
    """Executes RentSecure BLE commands against firmware, wifi, and local LAN server."""

    def __init__(
        self,
        firmware=None,
        cloud=None,
        local_server=None,
        local_port: int = DEFAULT_LOCAL_PORT,
        firmware_version: str = "1.0.0",
    ):
        self.firmware = firmware
        self.cloud = cloud
        self.local_server = local_server
        self.local_port = local_port
        self.firmware_version = firmware_version
        self._nonce = secrets.token_hex(16)
        self._lock = threading.Lock()

    def _identity(self) -> dict:
        from device_identity import load_identity, provision

        ident = load_identity()
        if ident is None:
            ident = provision()
        return ident

    def get_status(self) -> dict:
        import wifi
        from face_capture import list_registered_faces

        ident = self._identity()
        ssid = wifi.current_ssid()
        lan_ip = wifi.get_lan_ip()
        mode = None
        door_open = None
        alarm_active = False
        thermal_ok = False
        if self.firmware is not None:
            val = getattr(self.firmware.state, "value", "home")
            mode = (
                "Away"
                if val in ("away", "exit_delay", "entry_delay", "door_watch", "verifying", "alarm")
                else "Home"
            )
            door_open = bool(self.firmware.door_open)
            alarm_active = bool(getattr(self.firmware, "alarm_active", val == "alarm"))
            thermal_ok = self.firmware.thermal_addr is not None

        faces = list_registered_faces()
        return {
            "paired": bool(ident.get("paired", False)),
            "device_id": ident["device_id"],
            "mode": mode,
            "door_open": door_open,
            "alarm_active": alarm_active,
            "wifi_connected": ssid is not None,
            "ssid": ssid,
            "lan_ip": lan_ip,
            "local_port": self.local_port,
            "firmware": self.firmware_version,
            "thermal_ok": thermal_ok,
            "face_count": len(faces),
        }

    def get_pair_info(self) -> dict:
        ident = self._identity()
        if ident.get("paired", False):
            return {"error": "already_paired", "device_id": ident["device_id"]}
        return {
            "device_id": ident["device_id"],
            "secret": ident["secret"],
        }

    def handle_packet(self, raw_json: bytes) -> dict:
        try:
            req = json.loads(raw_json.decode("utf-8"))
        except Exception:
            return {"ok": False, "error": "invalid_json"}

        cmd = str(req.get("cmd") or "").strip()
        req_id = req.get("id")
        if not cmd:
            return {"ok": False, "id": req_id, "error": "missing_cmd"}

        with self._lock:
            ident = self._identity()
            paired = bool(ident.get("paired", False))

            if cmd == "ping":
                return {"ok": True, "id": req_id, "cmd": cmd, "data": self.get_status()}

            if cmd == "get_challenge":
                self._nonce = secrets.token_hex(16)
                return {
                    "ok": True,
                    "id": req_id,
                    "cmd": cmd,
                    "data": {"nonce": self._nonce, "paired": paired},
                }

            if paired and cmd not in ("ping", "get_challenge"):
                supplied = str(req.get("auth") or "")
                expected = sign_command(ident["secret"], self._nonce, cmd)
                if not hmac.compare_digest(supplied, expected):
                    return {
                        "ok": False,
                        "id": req_id,
                        "cmd": cmd,
                        "error": "unauthorized",
                    }
                self._nonce = secrets.token_hex(16)
            elif not paired and cmd not in UNPAIRED_COMMANDS:
                return {
                    "ok": False,
                    "id": req_id,
                    "cmd": cmd,
                    "error": "device_not_paired",
                }

            return self._dispatch(cmd, req_id, req, ident)

    def _dispatch(self, cmd: str, req_id, req: dict, ident: dict) -> dict:
        import wifi
        from device_identity import mark_paired
        from reset import reset_for_transfer

        if cmd == "claim":
            if ident.get("paired", False):
                return {"ok": False, "id": req_id, "cmd": cmd, "error": "already_paired"}
            secret = str(req.get("secret") or "")
            if not hmac.compare_digest(secret, ident["secret"]):
                return {"ok": False, "id": req_id, "cmd": cmd, "error": "invalid_secret"}
            mark_paired(True)
            return {"ok": True, "id": req_id, "cmd": cmd, "data": self.get_status()}

        if cmd == "wifi_scan":
            ssids = wifi.list_ssids()
            return {"ok": True, "id": req_id, "cmd": cmd, "data": {"ssids": ssids}}

        if cmd == "wifi_connect":
            ssid = str(req.get("ssid") or "").strip()
            password = str(req.get("password") or "")
            if not ssid:
                return {"ok": False, "id": req_id, "cmd": cmd, "error": "ssid_required"}
            ok, msg = wifi.connect(ssid, password)
            return {
                "ok": ok,
                "id": req_id,
                "cmd": cmd,
                "error": None if ok else msg,
                "data": {
                    "ssid": wifi.current_ssid(),
                    "lan_ip": wifi.get_lan_ip(),
                    "online": wifi.is_online() if ok else False,
                },
            }

        if cmd == "set_mode":
            mode = str(req.get("mode") or "")
            if mode not in ("Home", "Away"):
                return {"ok": False, "id": req_id, "cmd": cmd, "error": "invalid_mode"}
            if self.firmware is not None:
                if mode == "Away":
                    try:
                        self.firmware.arm(notify_mode_change=True)
                    except TypeError:
                        self.firmware.arm()
                else:
                    try:
                        self.firmware.disarm(notify_mode_change=True)
                    except TypeError:
                        self.firmware.disarm()
            return {"ok": True, "id": req_id, "cmd": cmd, "data": self.get_status()}

        if cmd == "silence_alarm":
            silenced = False
            if self.firmware is not None and hasattr(self.firmware, "silence_alarm"):
                silenced = bool(self.firmware.silence_alarm())
            if self.cloud is not None and hasattr(self.cloud, "mark_silenced"):
                self.cloud.mark_silenced()
            return {
                "ok": True,
                "id": req_id,
                "cmd": cmd,
                "data": {**self.get_status(), "silenced": silenced},
            }

        if cmd == "test_buzzer":
            if self.firmware is not None and self.firmware.buzzer is not None:
                try:
                    self.firmware.buzzer.on()
                    time.sleep(0.35)
                    self.firmware.buzzer.off()
                except Exception as e:
                    return {"ok": False, "id": req_id, "cmd": cmd, "error": str(e)}
            return {"ok": True, "id": req_id, "cmd": cmd}

        if cmd == "start_lan_preview":
            lan_token = None
            if self.local_server is not None:
                self.local_server.ensure_started()
                lan_token = self.local_server.issue_lan_token()
            lan_ip = wifi.get_lan_ip()
            if not lan_ip:
                return {
                    "ok": False,
                    "id": req_id,
                    "cmd": cmd,
                    "error": "wifi_not_connected",
                }
            qs = f"?token={lan_token}" if lan_token else ""
            return {
                "ok": True,
                "id": req_id,
                "cmd": cmd,
                "data": {
                    "lan_ip": lan_ip,
                    "port": self.local_port,
                    "lan_token": lan_token,
                    "ws_url": f"ws://{lan_ip}:{self.local_port}/ws/face-preview{qs}",
                    "http_url": f"http://{lan_ip}:{self.local_port}",
                },
            }

        if cmd == "stop_lan_preview":
            if self.local_server is not None:
                self.local_server.stop_preview()
            return {"ok": True, "id": req_id, "cmd": cmd}

        if cmd == "factory_reset":
            if self.local_server is not None:
                self.local_server.stop_preview()
            if self.firmware is not None:
                self.firmware.disarm()
                with self.firmware._face_lock:
                    self.firmware.face = None
            new_ident = reset_for_transfer(forget_wifi=True)
            if self.cloud is not None and hasattr(self.cloud, "reload_after_reset"):
                self.cloud.reload_after_reset(new_ident)
            return {
                "ok": True,
                "id": req_id,
                "cmd": cmd,
                "data": {
                    "paired": False,
                    "device_id": new_ident["device_id"],
                },
            }

        return {"ok": False, "id": req_id, "cmd": cmd, "error": "unknown_cmd"}

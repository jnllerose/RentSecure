#!/usr/bin/env python3
"""Local LAN HTTP + WebSocket server (port 8081) for offline face registration & status.

Protected by a short-lived random session token issued over authenticated BLE
(`start_lan_preview`) so other devices on a shared boarding-house Wi-Fi cannot
access the camera stream or modify enrolled faces.
"""

import asyncio
import base64
import hmac
import secrets
import threading
import time

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel


class NameBody(BaseModel):
    name: str


class LocalLanServer:
    def __init__(self, firmware=None, cloud=None, host="0.0.0.0", port=8081):
        self.firmware = firmware
        self.cloud = cloud
        self.host = host
        self.port = port
        self._thread = None
        self._server = None
        self._token_lock = threading.Lock()
        self._lan_token = None
        self._lan_token_exp = 0.0
        self._preview_lock = threading.Lock()
        self._preview_clients = 0
        self._latest_b64 = None
        self._latest_seq = 0
        self._state_lock = threading.Lock()
        self._face_status = "idle"
        self._face_count = 0
        self._face_label = None
        self._capture_cancel = threading.Event()
        self._capture_thread = None
        self._preview_thread = None
        self.app = self._build_app()

    def issue_lan_token(self, ttl_sec: float = 900.0) -> str:
        """Mint a short-lived LAN session token (returned only over authenticated BLE)."""
        tok = secrets.token_urlsafe(24)
        with self._token_lock:
            self._lan_token = tok
            self._lan_token_exp = time.monotonic() + ttl_sec
        return tok

    def revoke_lan_token(self) -> None:
        with self._token_lock:
            self._lan_token = None
            self._lan_token_exp = 0.0

    def verify_lan_token(self, token: str | None) -> bool:
        if not token:
            return False
        with self._token_lock:
            active = self._lan_token
            exp = self._lan_token_exp
        if not active or time.monotonic() > exp:
            return False
        return hmac.compare_digest(token, active)

    def _set_voice_paused(self, paused: bool) -> None:
        if self.firmware is None or self.firmware.voice is None:
            return
        if not paused and not getattr(self.firmware, "voice_sos_enabled", True):
            return
        fn = "pause" if paused else "resume"
        if hasattr(self.firmware.voice, fn):
            getattr(self.firmware.voice, fn)()

    def _update_preview_frame(self, raw_bytes: bytes) -> None:
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        with self._preview_lock:
            self._latest_b64 = b64
            self._latest_seq += 1

    def _ensure_preview_thread(self) -> None:
        if self._preview_thread is not None and self._preview_thread.is_alive():
            return
        if self._capture_thread is not None and self._capture_thread.is_alive():
            return

        def _loop():
            from face_capture import PreviewStreamer

            self._set_voice_paused(True)
            deadline = time.monotonic() + 120.0  # auto-release camera if forgotten open
            try:
                streamer = PreviewStreamer(width=320, height=240, quality=45)
                try:
                    while time.monotonic() < deadline:
                        fw_state = getattr(getattr(self.firmware, "state", None), "value", "home")
                        if fw_state != "home":
                            break
                        with self._preview_lock:
                            clients = self._preview_clients
                        with self._state_lock:
                            st = self._face_status
                        if clients <= 0 or st in ("capturing", "in_progress"):
                            break
                        t0 = time.monotonic()
                        raw = streamer.frame_bytes()
                        if raw:
                            self._update_preview_frame(raw)
                        elapsed = time.monotonic() - t0
                        if elapsed < 0.065:
                            time.sleep(0.065 - elapsed)
                finally:
                    streamer.close()
            except Exception as e:
                print("[local_server] preview error:", e)
            finally:
                self._set_voice_paused(False)

        self._preview_thread = threading.Thread(target=_loop, daemon=True)
        self._preview_thread.start()

    def stop_preview(self, wait: bool = False) -> None:
        self._capture_cancel.set()
        self.revoke_lan_token()
        with self._preview_lock:
            self._preview_clients = 0
        if wait:
            for th in (self._preview_thread, self._capture_thread):
                if th is not None and th.is_alive() and th is not threading.current_thread():
                    th.join(timeout=3.0)

    def ensure_started(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        def _serve():
            config = uvicorn.Config(
                self.app,
                host=self.host,
                port=self.port,
                log_level="warning",
                access_log=False,
            )
            self._server = uvicorn.Server(config)
            self._server.run()

        self._thread = threading.Thread(target=_serve, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stop_preview()
        if self._server is not None:
            self._server.should_exit = True

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="RentSecure Local LAN Server")

        def require_lan_token(
            token: str | None = Query(default=None),
            x_lan_token: str | None = Header(default=None),
        ) -> None:
            if not self.verify_lan_token(token or x_lan_token):
                raise HTTPException(status_code=401, detail="Invalid or expired LAN session token")

        @app.get("/api/status", dependencies=[Depends(require_lan_token)])
        def status():
            from face_capture import list_registered_faces

            with self._state_lock:
                st = {
                    "face_status": self._face_status,
                    "face_image_count": self._face_count,
                    "face_label": self._face_label,
                }
            return {
                **st,
                "registered_faces": list_registered_faces(),
            }

        @app.get("/api/face/list", dependencies=[Depends(require_lan_token)])
        def face_list():
            from face_capture import list_registered_faces

            return {"registered_faces": list_registered_faces()}

        @app.post("/api/face/start", dependencies=[Depends(require_lan_token)])
        def face_start():
            with self._state_lock:
                if self._capture_thread is not None and self._capture_thread.is_alive():
                    return {"status": self._face_status, "count": self._face_count}
                self._face_status = "capturing"
                self._face_count = 0
                self._capture_cancel.clear()

            if self._preview_thread is not None and self._preview_thread.is_alive():
                self._preview_thread.join(timeout=2.0)

            def _capture():
                from face_capture import DEFAULT_CAPTURE_COUNT, capture_faces

                self._set_voice_paused(True)
                with self._state_lock:
                    self._face_status = "in_progress"
                try:
                    def on_progress(n):
                        with self._state_lock:
                            self._face_count = n

                    captured = capture_faces(
                        name=None,
                        count=DEFAULT_CAPTURE_COUNT,
                        interval=0.25,
                        max_duration=35.0,
                        preview_cb=self._update_preview_frame,
                        progress_cb=on_progress,
                        cancel_check=lambda: self._capture_cancel.is_set(),
                        preview_interval=0.065,
                        raw_preview=True,
                    )
                    with self._state_lock:
                        self._face_count = captured
                        if self._capture_cancel.is_set():
                            self._face_status = "idle"
                        elif captured < 10:
                            self._face_status = "failed"
                        else:
                            self._face_status = "collected"
                except Exception as e:
                    print("[local_server] capture error:", e)
                    with self._state_lock:
                        self._face_status = "failed"
                finally:
                    self._set_voice_paused(False)

            self._capture_thread = threading.Thread(target=_capture, daemon=True)
            self._capture_thread.start()
            return {"status": "capturing"}

        @app.post("/api/face/confirm", dependencies=[Depends(require_lan_token)])
        def face_confirm(payload: NameBody):
            clean = payload.name.strip()
            if not clean:
                raise HTTPException(status_code=400, detail="name required")
            from face_capture import finalize_enrollment, list_registered_faces

            with self._state_lock:
                self._face_status = "training"
                self._face_label = clean
            ok, msg, count = finalize_enrollment(name=clean)
            if ok and self.firmware is not None:
                self.firmware.reload_face_model()
            faces = list_registered_faces() if ok else None
            if ok and self.cloud is not None:
                try:
                    self.cloud.client.report_face_status("trained", count, faces=faces)
                except Exception:
                    pass
            with self._state_lock:
                self._face_status = "trained" if ok else "failed"
                self._face_count = count
            return {
                "ok": ok,
                "status": self._face_status,
                "message": msg,
                "image_count": count,
                "registered_faces": faces or [],
            }

        @app.post("/api/face/cancel", dependencies=[Depends(require_lan_token)])
        def face_cancel():
            self._capture_cancel.set()
            with self._state_lock:
                self._face_status = "idle"
                self._face_count = 0
            return {"status": "idle"}

        @app.delete("/api/face/{face_name}", dependencies=[Depends(require_lan_token)])
        def face_delete(face_name: str):
            from face_capture import delete_registered_face

            has_model, faces, count = delete_registered_face(face_name)
            if self.firmware is not None:
                self.firmware.reload_face_model()
            if self.cloud is not None:
                try:
                    self.cloud.client.report_face_status(
                        "trained" if has_model else "not_enrolled",
                        count,
                        faces=faces,
                        cleared_delete=True,
                    )
                except Exception:
                    pass
            return {"registered_faces": faces}

        @app.websocket("/ws/face-preview")
        async def ws_preview(websocket: WebSocket, token: str = Query(default="")):
            if not self.verify_lan_token(token):
                await websocket.close(code=1008)
                return
            await websocket.accept()
            with self._preview_lock:
                self._preview_clients += 1
            self._ensure_preview_thread()
            last_seq = -1
            try:
                while True:
                    if not self.verify_lan_token(token):
                        await websocket.close(code=1008)
                        break
                    with self._preview_lock:
                        seq = self._latest_seq
                        b64 = self._latest_b64
                    if b64 is not None and seq != last_seq:
                        last_seq = seq
                        await websocket.send_json({"frame": b64, "seq": seq})
                    await asyncio.sleep(0.03)
            except WebSocketDisconnect:
                pass
            except Exception:
                pass
            finally:
                with self._preview_lock:
                    self._preview_clients = max(0, self._preview_clients - 1)

        return app

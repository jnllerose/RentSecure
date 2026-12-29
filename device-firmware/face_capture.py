#!/usr/bin/env python3
"""face_capture.py — capture + train a face, triggered from the app.

Runs inside the firmware process so it owns the camera (no conflict with the
web dashboard). Provides a low-latency live preview stream, a bounded capture
burst with live count reporting, and post-capture naming + on-device LBPH
training.
"""

import base64
import re
import shutil
import time
from pathlib import Path

from config import CAMERA, TRAINING

DEFAULT_CAPTURE_COUNT = 50


def _staging_dir() -> Path:
    return Path(TRAINING["face_dir"]).parent / "_pending"


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 _-]", "", (name or "").strip()).strip()
    return cleaned or "owner"


class PreviewStreamer:
    """Holds the camera open at 320x240 and yields lightweight JPEG frames quickly."""

    def __init__(self, width=320, height=240, quality=42):
        from picamera2 import Picamera2

        self.quality = quality
        self.picam2 = Picamera2()
        self.picam2.configure(
            self.picam2.create_preview_configuration(
                main={"size": (width, height), "format": "RGB888"},
                buffer_count=2,
            )
        )
        self.picam2.start()

    def frame_bytes(self):
        import cv2

        f = self.picam2.capture_array()
        ok, buf = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        return bytes(buf) if ok else None

    def frame(self):
        raw = self.frame_bytes()
        return base64.b64encode(raw).decode() if raw is not None else None

    def close(self):
        try:
            self.picam2.stop()
        except Exception:
            pass
        try:
            self.picam2.close()
        except Exception:
            pass


def capture_faces(
    name=None,
    count=DEFAULT_CAPTURE_COUNT,
    interval=0.25,
    max_duration=35.0,
    preview_cb=None,
    progress_cb=None,
    cancel_check=None,
    preview_interval=0.065,
    raw_preview=False,
):
    """Capture up to `count` face frames within `max_duration` seconds.

    If `name` is None, frames are staged in `_pending/` so the user can name
    the person after capturing. Calls `progress_cb(captured)` live.
    """
    import cv2
    from picamera2 import Picamera2

    from models import detect_faces_yunet, largest_face, resolve_sface_models

    use_yunet = resolve_sface_models() is not None

    out_dir = _staging_dir() if name is None else (Path(TRAINING["face_dir"]) / _safe_name(name))
    if name is None and out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    picam2 = Picamera2()
    picam2.configure(
        picam2.create_preview_configuration(
            main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"},
            buffer_count=2,
        )
    )
    picam2.start()

    captured = 0
    last_save = 0.0
    last_preview = 0.0
    last_report = 0.0
    last_reported_count = -1
    deadline = time.monotonic() + max_duration

    try:
        while captured < count and time.monotonic() < deadline:
            if cancel_check is not None and cancel_check():
                break

            now = time.monotonic()
            frame = picam2.capture_array()
            box = None

            if now - last_save >= interval:
                if use_yunet:
                    boxes = detect_faces_yunet(frame)
                    box = boxes[0] if boxes else None
                else:
                    box = largest_face(frame)
                if box is not None:
                    fname = out_dir / ("face_%d.jpg" % int(time.time() * 1000))
                    cv2.imwrite(str(fname), frame)
                    captured += 1
                    last_save = now

                    if progress_cb is not None and (
                        captured - last_reported_count >= 2 or (now - last_report >= 0.6)
                    ):
                        last_report = now
                        last_reported_count = captured
                        try:
                            progress_cb(captured)
                        except Exception:
                            pass

            if preview_cb is not None and (now - last_preview >= preview_interval):
                last_preview = now
                try:
                    small = cv2.resize(frame, (320, 240))
                    if box is not None:
                        sx = 320.0 / float(frame.shape[1])
                        sy = 240.0 / float(frame.shape[0])
                        x, y, w, h = box
                        cv2.rectangle(
                            small,
                            (int(x * sx), int(y * sy)),
                            (int((x + w) * sx), int((y + h) * sy)),
                            (40, 200, 110),
                            2,
                        )
                    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 42])
                    if ok:
                        raw = bytes(buf)
                        preview_cb(raw if raw_preview else base64.b64encode(raw).decode())
                except Exception:
                    pass

            time.sleep(0.03)
    finally:
        picam2.stop()
        picam2.close()

    if progress_cb is not None and captured != last_reported_count:
        try:
            progress_cb(captured)
        except Exception:
            pass
    return captured


def list_registered_faces():
    """Return sorted [{'name': str, 'image_count': int}, ...] from training/face/."""
    face_dir = Path(TRAINING["face_dir"])
    if not face_dir.is_dir():
        return []
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    profiles = []
    for person_dir in sorted(p for p in face_dir.iterdir() if p.is_dir() and not p.name.startswith("_")):
        count = sum(1 for img in person_dir.rglob("*") if img.suffix.lower() in exts)
        if count > 0:
            profiles.append({"name": person_dir.name, "image_count": count})
    return profiles


def delete_registered_face(name: str):
    """Remove a registered face folder and retrain (or clear) the LBPH model.

    Returns (has_model, faces_list, total_count).
    """
    from config import MODELS
    from train_on_device import train

    face_dir = Path(TRAINING["face_dir"]).resolve()
    target = (face_dir / name).resolve()
    if face_dir in target.parents and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)
    else:
        safe_target = (face_dir / _safe_name(name)).resolve()
        if face_dir in safe_target.parents and safe_target.is_dir():
            shutil.rmtree(safe_target, ignore_errors=True)

    faces = list_registered_faces()
    emb_path = Path(MODELS.get("face_embeddings", "models/face_embeddings.npz"))
    model_path = Path(MODELS["face_recognizer"])
    labels_path = Path(MODELS["face_labels"])
    if not faces:
        for p in (emb_path, model_path, labels_path):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
        return False, [], 0

    ok, _msg, count = train()
    return ok, faces, count


def finalize_enrollment(name="owner"):
    """Move staged captures under `training/face/<name>/` and train LBPH."""
    from train_on_device import train

    staging = _staging_dir()
    staged_files = sorted(staging.glob("*.jpg")) if staging.is_dir() else []
    if len(staged_files) < 10:
        return (
            False,
            "Only %d staged face(s) available — capture again in good light." % len(staged_files),
            len(staged_files),
        )

    safe = _safe_name(name)
    dest_dir = Path(TRAINING["face_dir"]) / safe
    if dest_dir.exists():
        shutil.rmtree(dest_dir, ignore_errors=True)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for src in staged_files:
        shutil.move(str(src), str(dest_dir / src.name))
    shutil.rmtree(staging, ignore_errors=True)

    return train()


def run_enrollment(
    name="owner",
    count=DEFAULT_CAPTURE_COUNT,
    interval=0.25,
    preview_cb=None,
    progress_cb=None,
    cancel_check=None,
    raw_preview=False,
):
    """Capture faces + train on-device immediately (legacy one-step helper)."""
    from train_on_device import train

    captured = capture_faces(
        name=name,
        count=count,
        interval=interval,
        preview_cb=preview_cb,
        progress_cb=progress_cb,
        cancel_check=cancel_check,
        raw_preview=raw_preview,
    )
    if captured < 10:
        return (
            False,
            "Only %d face(s) captured — face the camera in good light." % captured,
            captured,
        )
    return train()

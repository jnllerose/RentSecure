#!/usr/bin/env python3
"""face_capture.py — capture + train the owner's face, triggered from the app.

Runs inside the firmware process so it owns the camera (no conflict with the
web dashboard). Provides a low-latency live preview stream and a guided capture
burst, then trains the LBPH model on-device.
"""

import base64
import time
from pathlib import Path

import cv2

from config import CAMERA, TRAINING


class PreviewStreamer:
    """Holds the camera open at 320x240 and yields JPEG frames quickly."""

    def __init__(self, width=320, height=240, quality=50):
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
    name="owner",
    count=100,
    interval=0.35,
    preview_cb=None,
    preview_interval=0.12,
    raw_preview=False,
):
    """Capture `count` frames that contain a face while streaming smooth preview.

    `interval` controls how often a face crop is saved for training, while
    `preview_interval` keeps the live preview smooth (~8 FPS) in between saves.
    """
    from picamera2 import Picamera2

    from models import largest_face

    out_dir = Path(TRAINING["face_dir"]) / name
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
    attempts = 0
    max_attempts = max(count * 4, count + 60)
    last_save = 0.0
    last_preview = 0.0

    try:
        while captured < count and attempts < max_attempts:
            now = time.monotonic()
            frame = picam2.capture_array()
            box = None

            if now - last_save >= interval:
                attempts += 1
                box = largest_face(frame)
                if box is not None:
                    fname = out_dir / ("%s_%d.jpg" % (name, int(time.time() * 1000)))
                    cv2.imwrite(str(fname), frame)
                    captured += 1
                    last_save = now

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
                    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 50])
                    if ok:
                        raw = bytes(buf)
                        preview_cb(raw if raw_preview else base64.b64encode(raw).decode())
                except Exception:
                    pass

            time.sleep(0.03)
    finally:
        picam2.stop()
        picam2.close()
    return captured


def run_enrollment(
    name="owner",
    count=100,
    interval=0.35,
    preview_cb=None,
    raw_preview=False,
):
    """Capture faces + train on-device. Returns (ok, message, image_count)."""
    from train_on_device import train

    captured = capture_faces(
        name=name,
        count=count,
        interval=interval,
        preview_cb=preview_cb,
        raw_preview=raw_preview,
    )
    if captured < 10:
        return (
            False,
            "Only %d face(s) captured — face the camera in good light." % captured,
            captured,
        )
    return train()

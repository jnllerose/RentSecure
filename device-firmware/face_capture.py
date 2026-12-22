#!/usr/bin/env python3
"""face_capture.py — capture + train the owner's face, triggered from the app.

Runs inside the firmware process so it owns the camera (no conflict with the
web dashboard). Provides a live preview stream and a guided capture burst, then
trains the LBPH model on-device.
"""

import base64
import time
from pathlib import Path

import cv2

from config import CAMERA, TRAINING


class PreviewStreamer:
    """Holds the camera open and yields downscaled JPEG frames (base64)."""

    def __init__(self):
        from picamera2 import Picamera2

        self.picam2 = Picamera2()
        self.picam2.configure(self.picam2.create_preview_configuration(
            main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"}))
        self.picam2.start()

    def frame(self):
        f = self.picam2.capture_array()
        small = cv2.resize(f, (320, 240))
        ok, buf = cv2.imencode('.jpg', small, [cv2.IMWRITE_JPEG_QUALITY, 50])
        return base64.b64encode(buf).decode() if ok else None

    def close(self):
        try:
            self.picam2.stop()
        except Exception:
            pass
        try:
            self.picam2.close()
        except Exception:
            pass


def capture_faces(name="owner", count=100, interval=1.0, preview_cb=None):
    """Capture up to `count` frames that contain a face. Returns captured count."""
    from picamera2 import Picamera2

    from models import largest_face

    out_dir = Path(TRAINING["face_dir"]) / name
    out_dir.mkdir(parents=True, exist_ok=True)

    picam2 = Picamera2()
    picam2.configure(picam2.create_preview_configuration(
        main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"}))
    picam2.start()
    captured = 0
    try:
        for _ in range(count):
            frame = picam2.capture_array()
            box = largest_face(frame)
            if box is not None:
                fname = out_dir / ("%s_%d.jpg" % (name, int(time.time() * 1000)))
                cv2.imwrite(str(fname), frame)
                captured += 1

            if preview_cb is not None:
                try:
                    small = cv2.resize(frame, (320, 240))
                    ok, buf = cv2.imencode('.jpg', small, [cv2.IMWRITE_JPEG_QUALITY, 50])
                    if ok:
                        preview_cb(base64.b64encode(buf).decode())
                except Exception:
                    pass

            time.sleep(interval)
    finally:
        picam2.stop()
        picam2.close()
    return captured


def run_enrollment(name="owner", count=100, interval=1.0, preview_cb=None):
    """Capture faces + train on-device. Returns (ok, message, image_count)."""
    from train_on_device import train

    captured = capture_faces(name, count, interval, preview_cb)
    if captured < 10:
        return False, "Only %d face(s) captured — face the camera in good light." % captured, captured
    return train()

#!/usr/bin/env python3
"""face_capture.py — capture + train the owner's face, triggered from the app.

Runs inside the firmware process so it owns the camera (no conflict with the
web dashboard). Captures a short burst of frames, keeps the ones with a face,
then trains the LBPH model on-device.
"""

import time
from pathlib import Path

import cv2

from config import CAMERA, TRAINING


def capture_faces(name="owner", count=15, interval=2.0):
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
            time.sleep(interval)
    finally:
        picam2.stop()
        picam2.close()
    return captured


def run_enrollment(name="owner", count=15):
    """Capture faces + train on-device. Returns (ok, message, image_count)."""
    from train_on_device import train

    captured = capture_faces(name, count)
    if captured < 3:
        return False, "Only %d face(s) captured — face the camera in good light." % captured, captured
    return train()

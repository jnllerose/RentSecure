#!/usr/bin/env python3
"""Capture event snapshots / short video clips from the OV5647 (proof of intrusion).

Camera runs only during a confirmed alarm (privacy-preserving).
"""

import time
from pathlib import Path

from config import CAMERA

SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"


class MediaCapture:
    def __init__(self, snapshot_dir=None):
        self.dir = Path(snapshot_dir) if snapshot_dir else SNAPSHOT_DIR
        self.dir.mkdir(parents=True, exist_ok=True)

    def _preview_camera(self):
        from picamera2 import Picamera2
        picam2 = Picamera2()
        picam2.configure(picam2.create_preview_configuration(
            main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"}))
        picam2.start()
        return picam2

    def snapshot(self, tag="intrusion"):
        """Capture one JPEG. Returns the path (or None on failure)."""
        import cv2
        try:
            picam2 = self._preview_camera()
            try:
                # RGB888 is BGR byte order for OpenCV.
                frame = picam2.capture_array()
                path = self.dir / ("%s_%d.jpg" % (tag, int(time.time() * 1000)))
                cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
                return path
            finally:
                picam2.stop()
                picam2.close()
        except Exception as e:
            print("[media] snapshot failed:", e)
            return None

    def video(self, tag="intrusion", duration=10.0):
        """Record a short H.264 clip. Returns the path (or None on failure)."""
        try:
            from picamera2 import Picamera2
            from picamera2.encoders import H264Encoder
            picam2 = Picamera2()
            picam2.configure(picam2.create_video_configuration(main={"size": (640, 480)}))
            picam2.start()
            path = self.dir / ("%s_%d.h264" % (tag, int(time.time() * 1000)))
            picam2.start_recording(H264Encoder(bitrate=10_000_000), str(path))
            time.sleep(duration)
            picam2.stop_recording()
            picam2.close()
            return path
        except Exception as e:
            print("[media] video failed:", e)
            return None

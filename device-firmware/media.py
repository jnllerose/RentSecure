#!/usr/bin/env python3
"""Capture event snapshots / short MP4 video clips from the OV5647 (proof of intrusion).

Camera runs only during verification or a confirmed alarm (privacy-preserving).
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
        picam2.configure(
            picam2.create_preview_configuration(
                main={"size": (CAMERA["width"], CAMERA["height"]), "format": "RGB888"}
            )
        )
        picam2.start()
        return picam2

    def save_frame(self, frame, tag="intrusion"):
        """Save an already-captured BGR numpy frame as a JPEG without reopening the camera."""
        if frame is None:
            return None
        import cv2

        try:
            path = self.dir / ("%s_%d.jpg" % (tag, int(time.time() * 1000)))
            ok = cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
            return path if ok else None
        except Exception as e:
            print("[media] save_frame failed:", e)
            return None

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

    def video(self, tag="intrusion", duration=8.0):
        """Record a short MP4 video clip (using PyavOutput) or H.264 fallback.

        Returns the file Path (or None on failure).
        """
        picam2 = None
        try:
            from picamera2 import Picamera2
            from picamera2.encoders import H264Encoder

            picam2 = Picamera2()
            picam2.configure(
                picam2.create_video_configuration(main={"size": (640, 480)})
            )
            encoder = H264Encoder(bitrate=2_000_000)

            try:
                from picamera2.outputs import PyavOutput

                path = self.dir / ("%s_%d.mp4" % (tag, int(time.time() * 1000)))
                output = PyavOutput(str(path))
                picam2.start_recording(encoder, output)
            except Exception as pyav_err:
                print("[media] PyavOutput unavailable, falling back to raw .h264:", pyav_err)
                path = self.dir / ("%s_%d.h264" % (tag, int(time.time() * 1000)))
                picam2.start_recording(encoder, str(path))

            time.sleep(duration)
            picam2.stop_recording()
            return path
        except Exception as e:
            print("[media] video failed:", e)
            return None
        finally:
            if picam2 is not None:
                try:
                    picam2.close()
                except Exception:
                    pass

    def prune_old(self, keep: int = 20, protected_paths=None) -> int:
        """Delete oldest local snapshots/clips beyond `keep`, skipping queued files."""
        protected = {str(Path(p).resolve()) for p in (protected_paths or []) if p}
        try:
            files = sorted(
                (p for p in self.dir.iterdir() if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return 0
        removed = 0
        for p in files[max(0, int(keep)):]:
            try:
                if str(p.resolve()) in protected:
                    continue
                p.unlink()
                removed += 1
            except OSError:
                pass
        return removed

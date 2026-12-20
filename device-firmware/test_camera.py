#!/usr/bin/env python3
"""
test_camera.py — OV5647 IR-cut camera live stream test
======================================================

What this proves:
  * The CSI camera is detected and produces a live preview (no AI here).

Pre-requisite (fixes the known OV5647 reboot-detection bug from the paper):
  * In /boot/firmware/config.txt set:
        camera_auto_detect=0
        dtoverlay=ov5647
    then reboot, and confirm with:
        rpicam-hello --list-cameras
        (older OS: libcamera-hello --list-cameras)

What you learn:
  * The camera uses the CSI ribbon port, not USB. Metal contacts face the HDMI ports.
  * Picamera2 streams RGB frames; we convert RGB -> BGR for OpenCV display.
  * The IR-cut filter switches automatically in low light, so the image turns
    gray/monochrome in a dark room (normal, not a fault).

Controls while the preview window is focused:
  * 's'  = save a snapshot to snapshot.jpg
  * 'q'  = quit

Run:
  python3 test_camera.py
  python3 test_camera.py --width 1280 --height 720
"""

import argparse
import sys

from config import CAMERA


def main():
    ap = argparse.ArgumentParser(description="OV5647 live stream test")
    ap.add_argument("--width", type=int, default=CAMERA["width"])
    ap.add_argument("--height", type=int, default=CAMERA["height"])
    args = ap.parse_args()

    try:
        from picamera2 import Picamera2
        import cv2
    except ImportError as e:
        sys.exit("Missing dependency: %s\nRun: pip install picamera2 opencv-python" % e)

    cams = Picamera2.global_camera_info()
    if not cams:
        sys.exit(
            "No camera detected.\n"
            "  * Re-seat the CSI ribbon (metal contacts toward the HDMI ports).\n"
            "  * Add 'dtoverlay=ov5647' + 'camera_auto_detect=0' to /boot/firmware/config.txt\n"
            "  * Then reboot and try: rpicam-hello --list-cameras"
        )
    print("Detected camera: %s" % cams)

    picam2 = Picamera2()
    config = picam2.create_preview_configuration(
        main={"size": (args.width, args.height), "format": "RGB888"}
    )
    picam2.configure(config)
    picam2.start()

    print("\nLive preview started. Press 's' to snapshot, 'q' to quit.\n")
    try:
        while True:
            # Picamera2 format="RGB888" is already BGR byte order for OpenCV.
            bgr = picam2.capture_array()
            cv2.imshow("RentSecure OV5647 (q=quit, s=snapshot)", bgr)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                cv2.imwrite("snapshot.jpg", bgr)
                print("Saved snapshot.jpg")
    except cv2.error as e:
        sys.exit("OpenCV display failed (no DISPLAY over SSH? use web_viewer.py instead): %s" % e)
    finally:
        picam2.stop()
        picam2.close()
        cv2.destroyAllWindows()

    print("Camera test finished.")


if __name__ == "__main__":
    main()

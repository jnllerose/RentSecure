#!/usr/bin/env python3
"""
capture_training.py — capture the home owner's face images (headless, no OpenCV)
================================================================================

Captures still frames from the OV5647 and saves them to:

    training/face/<name>/    <- home-owner face images (for face recognition)

Works over SSH with NO display and NO OpenCV — it uses only picamera2 and
saves JPEGs directly. Face cropping is skipped here (do it on your laptop,
where you'll have OpenCV / face_recognition anyway).

Modes:
    Manual (default): press Enter to capture, type 'q' + Enter to quit.
    Auto (--auto N):  capture every N seconds.

Run:
    python capture_training.py --name alice
    python capture_training.py --name alice --auto 2 --count 30
"""

import argparse
import time
from pathlib import Path

from config import CAMERA, TRAINING


def main():
    ap = argparse.ArgumentParser(description="Capture the home owner's face images")
    ap.add_argument("--name", default=None, help="owner label/subfolder (default: timestamp)")
    ap.add_argument("--auto", type=float, default=None, metavar="SEC",
                    help="auto-capture every SEC seconds instead of manual Enter")
    ap.add_argument("--count", type=int, default=None, help="stop after N captures")
    ap.add_argument("--width", type=int, default=CAMERA["width"])
    ap.add_argument("--height", type=int, default=CAMERA["height"])
    args = ap.parse_args()

    from picamera2 import Picamera2

    label = args.name or time.strftime("%Y%m%d-%H%M%S")
    out_dir = Path(TRAINING["face_dir"]) / label
    out_dir.mkdir(parents=True, exist_ok=True)

    if not Picamera2.global_camera_info():
        print("No camera detected. Check the CSI ribbon and 'dtoverlay=ov5647'.")
        return

    picam2 = Picamera2()
    picam2.configure(picam2.create_preview_configuration(
        main={"size": (args.width, args.height), "format": "RGB888"}))
    picam2.start()
    time.sleep(1.0)   # let auto-exposure settle before the first capture

    print("Saving face images to:", out_dir)
    if args.auto:
        print("Auto mode: 1 frame every %.1fs. Ctrl+C to stop." % args.auto)
    else:
        print("Manual mode: press Enter to save, type 'q' + Enter to quit.")

    n = 0
    try:
        while True:
            if args.auto:
                time.sleep(args.auto)
            else:
                key = input("  [Enter=save, q=quit] ").strip().lower()
                if key == "q":
                    break

            fname = out_dir / ("%s_%d.jpg" % (label, int(time.time() * 1000)))
            picam2.capture_file(str(fname))
            n += 1
            print("  [%d] saved %s" % (n, fname.name))
            if args.count and n >= args.count:
                break
    except KeyboardInterrupt:
        pass
    finally:
        picam2.stop()
        picam2.close()

    print("Done. %d image(s) saved to %s" % (n, out_dir))


if __name__ == "__main__":
    main()

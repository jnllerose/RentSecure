#!/usr/bin/env python3
"""
test_person_detection.py — built-in YOLO 'person' detection with bounding boxes
===============================================================================

Uses the built-in COCO YOLOv8n model (no training) to detect people in the
OV5647 camera feed and draws bounding boxes + confidence.

This is the "intruder" detection path — it flags ANY person; the FaceRecognizer
(model.py) then decides whether it's the owner or someone else.

Run:
    python test_person_detection.py
    python test_person_detection.py --conf 0.5 --model yolov8n.pt
"""

import argparse

import cv2

from config import CAMERA, MODELS


def main():
    ap = argparse.ArgumentParser(description="YOLO person detection with bounding boxes")
    ap.add_argument("--model", default=MODELS["person_detector"], help="built-in COCO YOLO weights")
    ap.add_argument("--conf", type=float, default=0.4, help="confidence threshold")
    ap.add_argument("--width", type=int, default=CAMERA["width"])
    ap.add_argument("--height", type=int, default=CAMERA["height"])
    args = ap.parse_args()

    from models import PersonDetector

    print("Loading YOLO person detector (%s)..." % args.model)
    detector = PersonDetector(args.model, conf=args.conf)

    from picamera2 import Picamera2
    if not Picamera2.global_camera_info():
        print("No camera detected. Check the CSI ribbon and 'dtoverlay=ov5647'.")
        return
    picam2 = Picamera2()
    picam2.configure(picam2.create_preview_configuration(
        main={"size": (args.width, args.height), "format": "RGB888"}))
    picam2.start()

    print("Live person detection. 'q' to quit.\n")
    try:
        while True:
            # Picamera2 format="RGB888" is already BGR byte order for OpenCV.
            bgr = picam2.capture_array()
            boxes = detector.detect(bgr)
            annotated = detector.annotate(bgr, boxes)
            n = len(boxes) if boxes is not None else 0
            cv2.putText(annotated, "people: %d" % n, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
            cv2.imshow("person detection (q=quit)", annotated)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    except cv2.error as e:
        print("OpenCV display failed (no DISPLAY over SSH?): %s" % e)
    finally:
        picam2.stop()
        picam2.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

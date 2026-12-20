#!/usr/bin/env python3
"""train_on_device.py — train the owner's face model directly on the Pi.

Trains an OpenCV LBPH recognizer from training/face/<name>/*.jpg, capping the
number of images (default 150), and saves models/face_recognizer.yml +
models/face_labels.json. Works with NO internet and NO laptop.

Reports status ("in_progress" → "trained"/"failed") to the backend when the
device is online, so the app can show the enrollment state.

Usage:
    python3 train_on_device.py [--max-images 150] [--no-report]
"""

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from backend_client import BackendClient
from config import MODELS, TRAINING
from device_identity import load_identity
from models import largest_face

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _report(status, count=None):
    """Best-effort status report to the backend (ignore offline failures)."""
    try:
        identity = load_identity()
        if identity is None:
            return
        BackendClient.from_identity(identity).report_face_status(status, count)
    except Exception:
        pass


def collect_faces(max_images):
    face_dir = Path(TRAINING["face_dir"])
    if not face_dir.is_dir():
        sys.exit("No training images yet. Run: python3 capture_training.py --name owner")

    size = int(MODELS.get("face_size", 200))
    samples = []  # (label_id, name, gray_img)
    labels = {}
    label_id = 0
    skipped = 0

    person_dirs = sorted(p for p in face_dir.iterdir() if p.is_dir())
    for person_dir in person_dirs:
        if len(samples) >= max_images:
            break
        name = person_dir.name
        images = sorted(p for p in person_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
        if not images:
            continue
        labels[label_id] = name
        for img_path in images:
            if len(samples) >= max_images:
                break
            bgr = cv2.imread(str(img_path))
            if bgr is None:
                skipped += 1
                continue
            box = largest_face(bgr)
            if box is None:
                skipped += 1
                continue
            x, y, w, h = box
            gray = cv2.cvtColor(bgr[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
            gray = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
            gray = cv2.equalizeHist(gray)
            samples.append((label_id, name, gray))
        label_id += 1

    if not samples:
        sys.exit("No usable face images found (%d skipped)." % skipped)
    return samples, labels, skipped


def main():
    ap = argparse.ArgumentParser(description="Train the face model on-device")
    ap.add_argument("--max-images", type=int, default=150)
    ap.add_argument("--no-report", action="store_true", help="skip backend status reporting")
    args = ap.parse_args()

    if not hasattr(cv2, "face") or not hasattr(cv2.face, "LBPHFaceRecognizer_create"):
        sys.exit("cv2.face (LBPH) missing. Install python3-opencv / opencv-contrib-python.")

    if not args.no_report:
        _report("in_progress")

    t0 = time.time()
    try:
        samples, labels, skipped = collect_faces(args.max_images)
        faces = [s[2] for s in samples]
        y = np.array([s[0] for s in samples], dtype=np.int32)

        recognizer = cv2.face.LBPHFaceRecognizer_create(
            radius=1, neighbors=8, grid_x=8, grid_y=8
        )
        recognizer.train(faces, y)

        model_path = Path(MODELS["face_recognizer"])
        labels_path = Path(MODELS["face_labels"])
        model_path.parent.mkdir(parents=True, exist_ok=True)
        recognizer.save(str(model_path))
        labels_path.write_text(
            json.dumps({str(k): v for k, v in labels.items()}, indent=2) + "\n",
            encoding="utf-8",
        )

        elapsed = time.time() - t0
        print("Trained %d face image(s) (%d skipped) in %.2fs." % (len(faces), skipped, elapsed))
        print("Saved model to %s and %s" % (model_path, labels_path))
        if not args.no_report:
            _report("trained", len(faces))
    except SystemExit:
        raise
    except Exception as e:
        print("Training failed:", e)
        if not args.no_report:
            _report("failed")
        sys.exit(1)


if __name__ == "__main__":
    main()

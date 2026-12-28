#!/usr/bin/env python3
"""
train_face.py — Train an OpenCV LBPH face recognition model on your main machine
================================================================================

Collect face images on the Raspberry Pi (via the web dashboard's "Face Data"
card or capture_training.py), download the zip/folder to this machine, then run:

    python3 train_face.py --data training/face
    python3 train_face.py --zip face_dataset.zip
    python3 train_face.py --data training/face --eval

Expected folder layout:
    training/face/
        alice/
            alice_1700000001.jpg
            alice_1700000002.jpg
        bob/
            bob_1700000001.jpg

Outputs (ready to import in the Pi web dashboard):
    models/face_recognizer.yml
    models/face_labels.json

Requirements on the main machine:
    pip install opencv-contrib-python numpy
"""

import argparse
import json
import random
import sys
import tempfile
import zipfile
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def load_cv2():
    try:
        import cv2
        import numpy as np
    except ImportError as e:
        sys.exit(
            "Missing dependency: %s\n"
            "Install with: pip install opencv-contrib-python numpy" % e
        )
    if not hasattr(cv2, "face") or not hasattr(cv2.face, "LBPHFaceRecognizer_create"):
        sys.exit(
            "Your OpenCV build does not include cv2.face (LBPH).\n"
            "Fix with:\n"
            "  pip uninstall -y opencv-python opencv-python-headless\n"
            "  pip install opencv-contrib-python numpy"
        )
    return cv2, np


def detect_largest_face(cv2, cascade, bgr, min_size=(65, 65)):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    eq = cv2.GaussianBlur(clahe.apply(gray), (3, 3), 0)
    faces = cascade.detectMultiScale(eq, scaleFactor=1.1, minNeighbors=6, minSize=min_size)
    if len(faces) == 0:
        return None
    return max(faces, key=lambda f: f[2] * f[3])


def preprocess_face(cv2, bgr, box, size, margin_ratio=0.1):
    h_img, w_img = bgr.shape[:2]
    if box is not None:
        x, y, w, h = box
        mx = int(w * margin_ratio)
        my = int(h * margin_ratio)
        x1 = max(0, x - mx)
        y1 = max(0, y - my)
        x2 = min(w_img, x + w + mx)
        y2 = min(h_img, y + h + my)
        crop = bgr[y1:y2, x1:x2]
    else:
        crop = bgr
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (size, size), interpolation=cv2.INTER_AREA)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return cv2.GaussianBlur(clahe.apply(gray), (3, 3), 0)


def _find_haar_cascade(cv2):
    here = Path(__file__).resolve().parent
    candidates = [
        here / "models" / "haarcascade_frontalface_default.xml",
        here / "sensor-tests" / "models" / "haarcascade_frontalface_default.xml",
    ]
    if hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
        candidates.append(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
    candidates.extend([
        Path("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml"),
        Path("/usr/share/opencv/haarcascades/haarcascade_frontalface_default.xml"),
    ])
    for p in candidates:
        if p.exists():
            return str(p)
    sys.exit(
        "haarcascade_frontalface_default.xml not found.\n"
        "Install opencv-contrib-python (pip) or opencv-data (apt)."
    )


def collect_samples(cv2, data_dir, size, detect=True, augment=True):
    cascade = cv2.CascadeClassifier(_find_haar_cascade(cv2))
    person_dirs = sorted(p for p in data_dir.iterdir() if p.is_dir())
    if not person_dirs:
        sys.exit(
            "No person subfolders found inside %s.\n"
            "Expected layout: %s/<person_name>/*.jpg" % (data_dir, data_dir)
        )

    samples = []  # (label_id, name, gray_img, source_path)
    labels = {}
    skipped = 0

    for label_id, person_dir in enumerate(person_dirs):
        name = person_dir.name
        imgs = sorted(p for p in person_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
        if not imgs:
            continue
        labels[label_id] = name
        kept = 0
        for img_path in imgs:
            bgr = cv2.imread(str(img_path))
            if bgr is None:
                print("  [skip] unreadable: %s" % img_path)
                skipped += 1
                continue
            box = None
            if detect:
                box = detect_largest_face(cv2, cascade, bgr)
                if box is None:
                    print("  [skip] no face found: %s" % img_path)
                    skipped += 1
                    continue
            gray = preprocess_face(cv2, bgr, box, size)
            samples.append((label_id, name, gray, img_path))
            kept += 1
            if augment:
                # Mirror horizontally to double effective poses/lighting coverage
                samples.append((label_id, name, cv2.flip(gray, 1), img_path))
        print("Person '%s' (id=%d): %d face image(s) kept%s"
              % (name, label_id, kept, " (x2 with flip)" if augment else ""))

    if not samples:
        sys.exit(
            "No usable face images found (%d skipped).\n"
            "Try better lighting, facing the camera, or pass --no-detect if already cropped."
            % skipped
        )
    return samples, labels, skipped


def evaluate_split(cv2, np, samples, seed=42):
    """Quick 80/20 held-out sanity check (groups flips with originals)."""
    by_source = {}
    for label_id, name, gray, src in samples:
        by_source.setdefault(str(src), []).append((label_id, gray))

    sources = list(by_source.keys())
    if len(sources) < 5:
        print("\nSkipping --eval (need at least 5 distinct source images).")
        return

    rng = random.Random(seed)
    rng.shuffle(sources)
    split = max(1, int(len(sources) * 0.2))
    val_srcs = set(sources[:split])

    train_x, train_y = [], []
    val_items = []
    for src, items in by_source.items():
        if src in val_srcs:
            # Evaluate on the unflipped primary image only
            val_items.append(items[0])
        else:
            for label_id, gray in items:
                train_x.append(gray)
                train_y.append(label_id)

    rec = cv2.face.LBPHFaceRecognizer_create(radius=1, neighbors=8, grid_x=8, grid_y=8)
    rec.train(train_x, np.array(train_y, dtype=np.int32))

    dists = []
    correct = 0
    for true_label, gray in val_items:
        pred_label, dist = rec.predict(gray)
        dists.append(dist)
        if pred_label == true_label:
            correct += 1

    print("\nHeld-out eval (%d val image(s)):" % len(val_items))
    print("  accuracy : %.1f%% (%d/%d)" % (100.0 * correct / len(val_items), correct, len(val_items)))
    print("  distance : min=%.1f  median=%.1f  max=%.1f  (lower = closer match)"
          % (min(dists), sorted(dists)[len(dists) // 2], max(dists)))
    suggested = round(max(dists) + 12.0, 1)
    print("  suggested threshold: ~%.1f (default on Pi is 75.0)" % suggested)


def main():
    ap = argparse.ArgumentParser(description="Train LBPH face recognizer for RentSecure")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--data", default="training/face",
                     help="folder containing <name>/*.jpg subfolders (default: training/face)")
    src.add_argument("--zip", dest="zip_path", default=None,
                     help="zip downloaded from the Pi dashboard (extracts automatically)")
    ap.add_argument("--out-dir", default="models", help="output directory (default: models)")
    ap.add_argument("--size", type=int, default=200, help="square face crop size (default: 200)")
    ap.add_argument("--no-detect", action="store_true",
                    help="skip Haar face detection (use if images are already cropped faces)")
    ap.add_argument("--no-augment", action="store_true",
                    help="disable horizontal-flip augmentation")
    ap.add_argument("--eval", action="store_true",
                    help="run an 80/20 held-out check and print distance stats")
    args = ap.parse_args()

    cv2, np = load_cv2()

    tmp_ctx = None
    try:
        if args.zip_path:
            zp = Path(args.zip_path)
            if not zp.exists():
                sys.exit("Zip file not found: %s" % zp)
            tmp_ctx = tempfile.TemporaryDirectory(prefix="rentsecure_face_")
            extract_root = Path(tmp_ctx.name)
            with zipfile.ZipFile(zp, "r") as zf:
                zf.extractall(extract_root)
            # Support both face/<name>/*.jpg and <name>/*.jpg inside the zip
            if (extract_root / "face").is_dir():
                data_dir = extract_root / "face"
            elif (extract_root / "training" / "face").is_dir():
                data_dir = extract_root / "training" / "face"
            else:
                data_dir = extract_root
            print("Extracted %s -> %s" % (zp, data_dir))
        else:
            data_dir = Path(args.data)
            if not data_dir.exists():
                sys.exit("Data folder not found: %s" % data_dir)

        samples, labels, skipped = collect_samples(
            cv2, data_dir, size=args.size,
            detect=not args.no_detect, augment=not args.no_augment
        )

        if args.eval:
            evaluate_split(cv2, np, samples)

        faces = [s[2] for s in samples]
        y = np.array([s[0] for s in samples], dtype=np.int32)

        recognizer = cv2.face.LBPHFaceRecognizer_create(
            radius=1, neighbors=8, grid_x=8, grid_y=8
        )
        recognizer.train(faces, y)

        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        model_path = out_dir / "face_recognizer.yml"
        labels_path = out_dir / "face_labels.json"

        recognizer.save(str(model_path))
        labels_path.write_text(
            json.dumps({str(k): v for k, v in labels.items()}, indent=2) + "\n",
            encoding="utf-8",
        )

        print("\nTraining complete (%d sample(s), %d skipped)." % (len(faces), skipped))
        print("Saved:")
        print("  model  : %s" % model_path)
        print("  labels : %s" % labels_path)
        print("\nNext: upload both files in the Pi web dashboard -> 'Face Recognition Model'.")
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()

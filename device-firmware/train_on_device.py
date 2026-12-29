#!/usr/bin/env python3
"""train_on_device.py — train/build the owner's face model directly on the Pi.

Prefers OpenCV YuNet + SFace 128-D neural embeddings (`models/face_embeddings.npz`)
when the OpenCV Zoo ONNX models are present (~99.6% accuracy across IR & daylight),
falling back to CLAHE LBPH (`models/face_recognizer.yml`) otherwise.
Works completely offline with NO laptop or cloud dependency.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from backend_client import BackendClient
from config import MODELS, TRAINING
from device_identity import load_identity
from models import largest_face, normalize_gray_clahe, resolve_sface_models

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


def train_sface(max_per_person=60):
    """Extract 128-D SFace embeddings per person using YuNet 5-point alignment."""
    pair = resolve_sface_models()
    if pair is None:
        raise FileNotFoundError("YuNet/SFace ONNX models not found")
    yunet_path, sface_path = pair

    face_dir = Path(TRAINING["face_dir"])
    if not face_dir.is_dir():
        raise ValueError("No face images yet. Capture some first.")

    detector = cv2.FaceDetectorYN.create(str(yunet_path), "", (640, 480), 0.72, 0.3, 50)
    recognizer = cv2.FaceRecognizerSF.create(str(sface_path), "")

    arrays = {}
    labels = {}
    label_id = 0
    total_used = 0
    skipped = 0

    person_dirs = sorted(
        p for p in face_dir.iterdir() if p.is_dir() and not p.name.startswith("_")
    )
    for person_dir in person_dirs:
        name = person_dir.name
        images = sorted(p for p in person_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
        if not images:
            continue
        embs = []
        for img_path in images:
            if len(embs) >= max_per_person:
                break
            bgr = cv2.imread(str(img_path))
            if bgr is None or bgr.size == 0:
                skipped += 1
                continue
            h, w = bgr.shape[:2]
            if h < 48 or w < 48:
                skipped += 1
                continue
            detector.setInputSize((w, h))
            _, faces = detector.detect(bgr)
            if faces is None or len(faces) == 0:
                skipped += 1
                continue
            best = max(faces, key=lambda f: f[2] * f[3])
            aligned = recognizer.alignCrop(bgr, best)
            raw_gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
            if float(np.std(raw_gray)) < 12.0:
                skipped += 1
                continue
            feat = recognizer.feature(aligned).astype(np.float32).reshape(-1)
            norm = float(np.linalg.norm(feat))
            if norm <= 1e-8:
                skipped += 1
                continue
            embs.append(feat / norm)

        if embs:
            mat = np.vstack(embs).astype(np.float32)
            centroid = np.mean(mat, axis=0)
            centroid /= max(float(np.linalg.norm(centroid)), 1e-8)
            arrays[f"centroid_{label_id}"] = centroid.astype(np.float32)
            arrays[f"protos_{label_id}"] = mat
            labels[label_id] = name
            total_used += len(embs)
            label_id += 1

    if not arrays:
        raise ValueError("No usable face images found (%d skipped)." % skipped)

    emb_path = Path(MODELS.get("face_embeddings", "models/face_embeddings.npz"))
    labels_path = Path(MODELS["face_labels"])
    emb_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(str(emb_path), **arrays)
    labels_path.write_text(
        json.dumps({str(k): v for k, v in labels.items()}, indent=2) + "\n",
        encoding="utf-8",
    )
    return (
        True,
        "Trained SFace embeddings from %d face image(s) (%d skipped)" % (total_used, skipped),
        total_used,
    )


def collect_faces(max_per_person=60):
    face_dir = Path(TRAINING["face_dir"])
    if not face_dir.is_dir():
        raise ValueError("No face images yet. Capture some first.")

    size = int(MODELS.get("face_size", 200))
    samples = []  # (label_id, name, gray_img)
    labels = {}
    label_id = 0
    skipped = 0

    person_dirs = sorted(
        p for p in face_dir.iterdir() if p.is_dir() and not p.name.startswith("_")
    )
    for person_dir in person_dirs:
        name = person_dir.name
        images = sorted(p for p in person_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
        if not images:
            continue
        kept = 0
        for img_path in images:
            if kept >= max_per_person:
                break
            bgr = cv2.imread(str(img_path))
            if bgr is None:
                skipped += 1
                continue
            box = largest_face(bgr, min_neighbors=5, min_size=(48, 48))
            if box is None:
                skipped += 1
                continue
            x, y, w, h = box
            raw_gray = cv2.cvtColor(bgr[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
            if float(np.std(raw_gray)) < 14.0:
                skipped += 1
                continue
            gray = cv2.resize(raw_gray, (size, size), interpolation=cv2.INTER_AREA)
            gray = normalize_gray_clahe(gray)
            samples.append((label_id, name, gray))
            samples.append((label_id, name, cv2.flip(gray, 1)))
            kept += 1
        if kept > 0:
            labels[label_id] = name
            label_id += 1

    if not samples:
        raise ValueError("No usable face images found (%d skipped)." % skipped)
    return samples, labels, skipped


def train_lbph(max_per_person=60):
    """Legacy fallback: train LBPH on-device using CLAHE + horizontal flip."""
    if not hasattr(cv2, "face") or not hasattr(cv2.face, "LBPHFaceRecognizer_create"):
        raise RuntimeError(
            "cv2.face (LBPH) missing. Install python3-opencv / opencv-contrib-python."
        )

    samples, labels, skipped = collect_faces(max_per_person)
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
    return True, "Trained %d LBPH face image(s) (%d skipped)" % (len(faces), skipped), len(faces)


def train(max_per_person=60):
    """Train on-device face model (SFace neural embeddings if available, else LBPH)."""
    if resolve_sface_models() is not None:
        return train_sface(max_per_person)
    return train_lbph(max_per_person)


def main():
    ap = argparse.ArgumentParser(description="Train the face model on-device")
    ap.add_argument("--max-images", type=int, default=60, help="max raw images per person")
    ap.add_argument("--no-report", action="store_true", help="skip backend status reporting")
    args = ap.parse_args()

    if not args.no_report:
        _report("in_progress")
    try:
        ok, msg, count = train(args.max_images)
        print(msg)
        if not args.no_report:
            _report("trained", count)
    except Exception as e:
        print("Training failed:", e)
        if not args.no_report:
            _report("failed")
        raise SystemExit(1)


if __name__ == "__main__":
    main()

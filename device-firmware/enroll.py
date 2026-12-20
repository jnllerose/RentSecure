#!/usr/bin/env python3
"""enroll.py — Raspberry Pi side of face enrollment.

Uploads captured face images to the backend, or downloads the trained model.

Usage:
    python3 enroll.py upload [--name owner] [--base-url http://host:8000]
    python3 enroll.py download [--base-url http://host:8000]
"""

import argparse
import sys
from pathlib import Path

from backend_client import BackendClient
from config import MODELS, TRAINING
from device_identity import load_identity

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _client(args):
    identity = load_identity()
    if not identity:
        sys.exit("Device not provisioned. Run: python3 device_identity.py")
    return BackendClient.from_identity(identity, base_url=args.base_url)


def cmd_upload(args):
    client = _client(args)
    face_dir = Path(TRAINING["face_dir"])
    if not face_dir.is_dir():
        sys.exit("No training images yet. Run: python3 capture_training.py --name owner")

    names = [args.name] if args.name else sorted(
        p.name for p in face_dir.iterdir() if p.is_dir()
    )
    if not names:
        sys.exit("No person subfolders inside %s" % face_dir)

    total = ok = 0
    for name in names:
        person_dir = face_dir / name
        images = sorted(
            p for p in person_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS
        )
        for img in images:
            total += 1
            success, body = client.upload_face_image(img, name)
            if success:
                ok += 1
                print("  [ok] %s" % img)
            else:
                print("  [fail] %s -> %s" % (img, body))
    print("Uploaded %d/%d image(s)." % (ok, total))


def cmd_download(args):
    client = _client(args)
    model_path = Path(MODELS["face_recognizer"])
    labels_path = Path(MODELS["face_labels"])
    model_path.parent.mkdir(parents=True, exist_ok=True)
    ok, err = client.download_face_model(model_path, labels_path)
    if not ok:
        sys.exit("Download failed: %s" % err)
    print("Saved model to %s and %s" % (model_path, labels_path))


def main():
    ap = argparse.ArgumentParser(description="Face enrollment (Pi side)")
    ap.add_argument("command", choices=["upload", "download"])
    ap.add_argument("--name", default=None, help="owner label to upload (default: all)")
    ap.add_argument(
        "--base-url",
        default=None,
        help="backend URL (default: $API_BASE_URL or http://localhost:8000)",
    )
    args = ap.parse_args()

    if args.command == "upload":
        cmd_upload(args)
    else:
        cmd_download(args)


if __name__ == "__main__":
    main()

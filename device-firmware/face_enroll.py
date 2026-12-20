#!/usr/bin/env python3
"""face_enroll.py — laptop side of face enrollment.

Download captured face images from the backend for training, and upload the
trained LBPH model back. Uses a Bearer token (your account) — the same one the
mobile app uses.

Usage:
    export RENTSECURE_TOKEN=<access_token>   # or pass --token
    python3 face_enroll.py download          # -> training/face/<name>/*.jpg
    python3 train_face.py --data training/face
    python3 face_enroll.py upload            # reads models/face_recognizer.yml + face_labels.json
"""

import argparse
import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

API_BASE_URL = os.environ.get("RENTSECURE_API_URL", "http://localhost:8000").rstrip("/")


def _request(method, path, token, payload=None, timeout=30.0):
    url = API_BASE_URL + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return None, str(e).encode()


def cmd_download(args):
    status, body = _request("GET", "/api/face-images", args.token)
    if status != 200:
        sys.exit("Download failed (%s): %s" % (status, body.decode(errors="replace")))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        zf.extractall(out_dir)
    print("Extracted face images to %s" % out_dir)
    print("Next: python3 train_face.py --data %s" % out_dir)


def cmd_upload(args):
    model_path = Path(args.model)
    labels_path = Path(args.labels)
    if not model_path.exists() or not labels_path.exists():
        sys.exit(
            "Missing %s or %s. Train first with train_face.py." % (model_path, labels_path)
        )
    payload = {
        "model": model_path.read_text(encoding="utf-8"),
        "labels": labels_path.read_text(encoding="utf-8"),
    }
    status, body = _request("POST", "/api/face-model", args.token, payload)
    if status != 201:
        sys.exit("Upload failed (%s): %s" % (status, body.decode(errors="replace")))
    print("Uploaded model. On the Pi run: python3 enroll.py download")


def main():
    ap = argparse.ArgumentParser(description="Face enrollment (laptop side)")
    ap.add_argument("command", choices=["download", "upload"])
    ap.add_argument(
        "--token",
        default=os.environ.get("RENTSECURE_TOKEN"),
        help="Bearer token (default: $RENTSECURE_TOKEN)",
    )
    ap.add_argument("--out-dir", default="training/face", help="where to extract images")
    ap.add_argument("--model", default="models/face_recognizer.yml")
    ap.add_argument("--labels", default="models/face_labels.json")
    args = ap.parse_args()

    if not args.token:
        sys.exit("No token. Set RENTSECURE_TOKEN or pass --token.")

    if args.command == "download":
        cmd_download(args)
    else:
        cmd_upload(args)


if __name__ == "__main__":
    main()

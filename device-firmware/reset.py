#!/usr/bin/env python3
"""Reset (wipe) the device for ownership transfer.

Deletes the device identity, face data, trained face model, offline queue, and
snapshots so the device can be handed to a new owner (privacy). Shared models
(the YOLO person detector and Haar cascade) are preserved. Re-provision
afterward with device_identity.py and re-run setup.
"""

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

TO_WIPE = [
    HERE / ".device_identity.json",
    HERE / ".firmware_version",
    HERE / "offline_queue.db",
    HERE / "offline_queue.db-wal",
    HERE / "offline_queue.db-shm",
    HERE / "training",
    HERE / "snapshots",
    HERE / ".backup",
]

# Owner-specific face model only — the YOLO person detector and Haar cascade
# are shared and must survive an ownership transfer.
FACE_MODEL = [
    HERE / "models" / "face_recognizer.yml",
    HERE / "models" / "face_labels.json",
]


def wipe():
    removed = []
    for path in TO_WIPE + FACE_MODEL:
        try:
            if path.is_file():
                path.unlink()
                removed.append(path.name)
            elif path.is_dir():
                shutil.rmtree(path)
                removed.append(path.name + "/")
        except Exception:
            pass
    return removed


if __name__ == "__main__":
    removed = wipe()
    print("Wiped %d item(s):" % len(removed))
    for r in removed:
        print("  -", r)
    print("\nDevice is ready for a new owner.")
    print("Re-provision: python3 device_identity.py")

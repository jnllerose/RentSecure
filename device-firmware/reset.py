#!/usr/bin/env python3
"""Reset (wipe) the device for ownership transfer.

Deletes local device identity, face data, trained face model, offline queue,
synced contacts/settings cache, and snapshots so the device can be handed to a
new owner without exposing previous owner data — while preserving the previous
owner's historical events in their cloud account.
"""

import shutil
from pathlib import Path

from device_identity import provision

HERE = Path(__file__).resolve().parent

TO_WIPE = [
    HERE / ".device_identity.json",
    HERE / ".firmware_version",
    HERE / ".synced_config.json",
    HERE / "offline_queue.db",
    HERE / "offline_queue.db-wal",
    HERE / "offline_queue.db-shm",
    HERE / "training",
    HERE / "snapshots",
    HERE / ".backup",
]

# Owner-specific face data only — shared YOLO, YuNet, SFace ONNX, and Haar
# models must survive an ownership transfer.
FACE_MODEL = [
    HERE / "models" / "face_embeddings.npz",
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


def reset_for_transfer(name: str = "", forget_wifi: bool = False) -> dict:
    """Wipe local owner data and provision a fresh unpaired device identity."""
    wipe()
    if forget_wifi:
        try:
            import wifi

            wifi.forget_saved_wifi()
        except Exception:
            pass
    return provision(name=name)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Wipe RentSecure device for ownership transfer")
    ap.add_argument("--forget-wifi", action="store_true", help="also delete saved Wi-Fi profiles")
    ap.add_argument("--provision", action="store_true", help="provision a fresh unpaired identity")
    args = ap.parse_args()

    removed = wipe()
    print("Wiped %d item(s):" % len(removed))
    for r in removed:
        print("  -", r)
    if args.forget_wifi:
        import wifi

        dropped = wifi.forget_saved_wifi()
        print("Forgot %d Wi-Fi profile(s): %s" % (len(dropped), dropped))
    if args.provision:
        ident = provision()
        print("Provisioned fresh unpaired device_id:", ident["device_id"])
    else:
        print("\nDevice is ready for a new owner.")
        print("Re-provision: python3 device_identity.py")

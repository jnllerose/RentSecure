#!/usr/bin/env python3
"""Device identity & provisioning helper.

Generates and stores a device_id + secret locally, matching the backend's
per-device auth (X-Device-Id / X-Device-Key). Also tracks whether the device
is currently paired to an owner account.
"""

import json
import secrets
import uuid
from pathlib import Path

IDENTITY_PATH = Path(__file__).resolve().parent / ".device_identity.json"


def load_identity() -> dict | None:
    if IDENTITY_PATH.exists():
        data = json.loads(IDENTITY_PATH.read_text(encoding="utf-8"))
        data.setdefault("paired", False)
        return data
    return None


def save_identity(identity: dict) -> dict:
    IDENTITY_PATH.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    IDENTITY_PATH.chmod(0o600)
    return identity


def mark_paired(paired: bool = True) -> dict | None:
    identity = load_identity()
    if identity is None:
        return None
    if bool(identity.get("paired")) != bool(paired):
        identity["paired"] = bool(paired)
        save_identity(identity)
    return identity


def provision(name: str = "") -> dict:
    """Create (or overwrite) an unpaired device identity. Returns the identity dict."""
    identity = {
        "device_id": uuid.uuid4().hex,
        "secret": secrets.token_urlsafe(32),
        "name": name,
        "paired": False,
    }
    return save_identity(identity)


if __name__ == "__main__":
    import sys

    name = sys.argv[1] if len(sys.argv) > 1 else ""
    existing = load_identity()
    if existing and "--force" not in sys.argv:
        print("Device already provisioned:")
        print("  device_id:", existing["device_id"])
        print("  paired:   ", existing.get("paired", False))
        print("  name:      ", existing.get("name", ""))
        print("  secret stored in:", IDENTITY_PATH)
        print("  Re-run with --force to regenerate (and re-register on the backend).")
    else:
        identity = provision(name)
        print("Provisioned new device:")
        print("  device_id:", identity["device_id"])
        print("  secret:   ", identity["secret"], "  <-- copy now; shown once")
        print("  stored at:", IDENTITY_PATH)
        print("\nRegister this device_id + secret in the app/backend to bind it.")

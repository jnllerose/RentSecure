#!/usr/bin/env python3
"""OTA firmware updater — check, download, verify (sha256), apply, rollback."""

import hashlib
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

FIRMWARE_DIR = Path(__file__).resolve().parent
VERSION_FILE = FIRMWARE_DIR / ".firmware_version"
BACKUP_DIR = FIRMWARE_DIR / ".backup"

_IGNORE = shutil.ignore_patterns(
    ".backup", ".git", "snapshots", "models", "training",
    "__pycache__", "*.db*", ".env", ".device_identity.json",
)


def current_version() -> str:
    return VERSION_FILE.read_text().strip() if VERSION_FILE.exists() else "dev"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class OtaUpdater:
    def __init__(self, client, firmware_dir=None):
        self.client = client
        self.dir = Path(firmware_dir) if firmware_dir else FIRMWARE_DIR

    def check(self):
        return self.client.get_firmware()

    def update(self):
        """Download + verify + apply if a newer version exists. Returns (updated, message)."""
        meta = self.check()
        if meta is None:
            return False, "no firmware info"
        version, url, sha256 = meta
        if version == current_version():
            return False, "already up to date"

        tmpdir = Path(tempfile.mkdtemp())
        tarball = tmpdir / "firmware.tar.gz"
        try:
            urllib.request.urlretrieve(url, tarball)
            if _sha256(tarball) != sha256:
                return False, "checksum mismatch"

            if BACKUP_DIR.exists():
                shutil.rmtree(BACKUP_DIR)
            shutil.copytree(self.dir, BACKUP_DIR, ignore=_IGNORE)

            with tarfile.open(tarball) as tf:
                tf.extractall(self.dir)
            VERSION_FILE.write_text(version)
            return True, "updated to %s" % version
        except Exception as e:
            # Rollback to the previous version on failure.
            try:
                if BACKUP_DIR.exists():
                    shutil.rmtree(self.dir, ignore_errors=True)
                    shutil.copytree(BACKUP_DIR, self.dir)
            except Exception:
                pass
            return False, str(e)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def restart(self):
        """Restart the firmware: systemd if available, else self-exec."""
        try:
            subprocess.run(["sudo", "systemctl", "restart", "rentsecure"], check=True)
        except Exception:
            import os
            import sys
            os.execv(sys.executable, [sys.executable] + sys.argv)

#!/usr/bin/env python3
"""Pairing — expose the device identity as a scannable QR code.

Lets a renter pair the device with the mobile app by scanning a QR code shown
in the WiFi setup portal — no SSH or terminal needed.
"""

import json
from io import BytesIO

import qrcode
import qrcode.image.svg

from device_identity import load_identity, provision


def pairing_payload():
    """Return {device_id, secret}, provisioning a fresh identity if needed."""
    identity = load_identity()
    if identity is None:
        identity = provision()
    return {"device_id": identity["device_id"], "secret": identity["secret"]}


def pairing_json() -> str:
    """The scannable payload (JSON). The app parses this on scan."""
    return json.dumps(pairing_payload())


def make_qr_svg(data: str) -> str:
    """Return an inline SVG string encoding `data` as a QR code."""
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage)
    buf = BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")

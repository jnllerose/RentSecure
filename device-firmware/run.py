#!/usr/bin/env python3
"""run.py — start the firmware with cloud sync, LAN preview server, BLE, and GSM/media."""

import argparse

from ble_server import BleServer
from cloud import CloudSync
from firmware import Firmware
from local_server import LocalLanServer


def main():
    ap = argparse.ArgumentParser(description="RentSecure firmware + cloud + BLE")
    ap.add_argument(
        "--base-url",
        default=None,
        help="backend base URL (default: API_BASE_URL env or http://localhost:8000)",
    )
    ap.add_argument("--exit-delay", type=float, default=30.0)
    ap.add_argument("--entry-delay", type=float, default=0.0)
    ap.add_argument("--verify-window", type=float, default=6.0)
    ap.add_argument("--post-close-watch", type=float, default=12.0)
    ap.add_argument("--alarm-duration", type=float, default=60.0)
    ap.add_argument("--with-gsm", action="store_true", help="enable GSM SMS alerts")
    ap.add_argument("--with-media", action="store_true", help="enable snapshot/video capture")
    ap.add_argument("--local-port", type=int, default=8081, help="LAN server port")
    ap.add_argument("--no-ble", action="store_true", help="disable BLE GATT server")
    ap.add_argument(
        "--contacts",
        default="",
        help="comma-separated emergency numbers for SMS alerts",
    )
    args = ap.parse_args()

    gsm = None
    media = None
    if args.with_gsm:
        from gsm import GSMModule

        gsm = GSMModule()
    if args.with_media:
        from media import MediaCapture

        media = MediaCapture()

    contacts = [c.strip() for c in args.contacts.split(",") if c.strip()]

    firmware = Firmware(
        exit_delay=args.exit_delay,
        entry_delay=args.entry_delay,
        verify_window=args.verify_window,
        post_close_watch=args.post_close_watch,
        alarm_duration=args.alarm_duration,
    )
    cloud = None
    try:
        cloud = (
            CloudSync(base_url=args.base_url, gsm=gsm, contacts=contacts, media=media)
            .attach(firmware)
            .start()
        )
    except RuntimeError as e:
        print("[run] cloud sync disabled:", e)

    local_srv = LocalLanServer(firmware=firmware, cloud=cloud, port=args.local_port)
    local_srv.ensure_started()

    def release_previews():
        if cloud is not None:
            cloud.stop_preview(wait=True)
        local_srv.stop_preview(wait=True)

    firmware._before_camera_open = release_previews

    ble = None
    if not args.no_ble:
        ble = BleServer(firmware=firmware, cloud=cloud, local_server=local_srv).start()

    try:
        firmware.run()
    except KeyboardInterrupt:
        print("\n[run] stopping")
    finally:
        if ble:
            ble.stop()
        local_srv.stop()
        if cloud:
            cloud.stop()
        firmware.stop()


if __name__ == "__main__":
    main()

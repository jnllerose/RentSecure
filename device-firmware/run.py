#!/usr/bin/env python3
"""run.py — start the firmware with cloud sync + optional GSM/media alerts."""

import argparse

from cloud import CloudSync
from firmware import Firmware


def main():
    ap = argparse.ArgumentParser(description="RentSecure firmware + cloud sync")
    ap.add_argument("--base-url", default=None,
                    help="backend base URL (default: API_BASE_URL env or http://localhost:8000)")
    ap.add_argument("--exit-delay", type=float, default=30.0)
    ap.add_argument("--entry-delay", type=float, default=15.0)
    ap.add_argument("--verify-window", type=float, default=8.0)
    ap.add_argument("--alarm-duration", type=float, default=60.0)
    ap.add_argument("--with-gsm", action="store_true", help="enable GSM SMS alerts")
    ap.add_argument("--with-media", action="store_true", help="enable snapshot/video capture")
    ap.add_argument("--contacts", default="",
                    help="comma-separated emergency numbers for SMS alerts")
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
        alarm_duration=args.alarm_duration,
    )
    cloud = None
    try:
        try:
            cloud = (
                CloudSync(base_url=args.base_url, gsm=gsm, contacts=contacts, media=media)
                .attach(firmware)
                .start()
            )
        except RuntimeError as e:
            print("[run] cloud sync disabled:", e)
        firmware.run()
    except KeyboardInterrupt:
        print("\n[run] stopping")
    finally:
        if cloud:
            cloud.stop()
        firmware.stop()


if __name__ == "__main__":
    main()

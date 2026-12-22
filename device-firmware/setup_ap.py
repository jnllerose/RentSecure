#!/usr/bin/env python3
"""Auto setup-mode watcher (AP + captive portal when offline).

When the Pi has no internet — at first boot, after moving to a new Wi-Fi, or
after an ownership transfer — it hosts a `RentSecure-Setup` access point and the
captive portal so the renter can (re)provision Wi-Fi. It stops automatically
once the Pi is online again.

Requires hostapd + dnsmasq (see SETUP.md) and the `rentsecure-setup` systemd
unit to run this on boot.
"""

import subprocess
import time

import wifi

AP_SSID = "RentSecure-Setup"
GRACE_SEC = 45       # wait this long after boot before entering AP mode
CHECK_INTERVAL = 15  # seconds between online checks
WLAN = "wlan0"
PORTAL_DIR = "/home/adminpi/RentSecure/device-firmware"
UVICORN = "/home/adminpi/RentSecure/sensor-tests/venv/bin/uvicorn"


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def _ap_active():
    return _run(["systemctl", "is-active", "--quiet", "hostapd"]).returncode == 0


def start_ap():
    """Release wlan0 from NetworkManager and start the setup access point."""
    _run(["nmcli", "device", "set", WLAN, "managed", "no"])
    _run(["systemctl", "start", "hostapd"])
    time.sleep(2)  # let hostapd bring wlan0 up
    _run(["ip", "addr", "add", "192.168.4.1/24", "dev", WLAN])
    _run(["systemctl", "start", "dnsmasq"])


def stop_ap():
    """Stop the access point and hand wlan0 back to NetworkManager."""
    _run(["systemctl", "stop", "dnsmasq"])
    _run(["systemctl", "stop", "hostapd"])
    _run(["ip", "addr", "del", "192.168.4.1/24", "dev", WLAN])
    _run(["nmcli", "device", "set", WLAN, "managed", "yes"])


def start_portal():
    subprocess.Popen(
        [UVICORN, "setup_server:app", "--host", "0.0.0.0", "--port", "8081"],
        cwd=PORTAL_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_portal():
    _run(["pkill", "-f", "uvicorn setup_server"])


def main():
    time.sleep(GRACE_SEC)
    while True:
        if wifi.is_associated():
            # Connected to a Wi-Fi network (even if its internet is down), so
            # we are NOT in re-provision mode. Keep the AP off.
            if _ap_active():
                stop_portal()
                stop_ap()
                print("[setup] associated to Wi-Fi — AP + portal stopped")
        else:
            # Not connected to any Wi-Fi (first boot / moved / network gone).
            if not _ap_active():
                print("[setup] not connected to Wi-Fi — starting AP '%s' + portal" % AP_SSID)
                start_ap()
                time.sleep(2)
                start_portal()
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()

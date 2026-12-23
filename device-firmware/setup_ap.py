#!/usr/bin/env python3
"""Auto setup-mode watcher (AP + captive portal when offline).

When the Pi has no Wi-Fi association — at first boot, after moving to a new
Wi-Fi, or after an ownership transfer — it hosts a `RentSecure-Setup` access
point with authoritative DHCP/DNS and serves the captive portal on
http://192.168.4.1:8081/.
"""

import subprocess
import time
from pathlib import Path

import wifi

AP_SSID = "RentSecure-Setup"
AP_IP = "192.168.4.1"
GRACE_SEC = 45       # wait this long after boot before entering AP mode
CHECK_INTERVAL = 15  # seconds between association checks
WLAN = "wlan0"
PORTAL_DIR = "/home/adminpi/RentSecure/device-firmware"
UVICORN = "/home/adminpi/RentSecure/sensor-tests/venv/bin/uvicorn"

HOSTAPD_CONF = """interface=wlan0
driver=nl80211
ssid=RentSecure-Setup
hw_mode=g
channel=6
country_code=PH
ieee80211n=1
wmm_enabled=1
auth_algs=1
ignore_broadcast_ssid=0
"""

DNSMASQ_CONF = """interface=wlan0
listen-address=192.168.4.1
bind-interfaces
dhcp-authoritative
no-resolv
no-poll
dhcp-range=192.168.4.10,192.168.4.100,255.255.255.0,12h
dhcp-option=3,192.168.4.1
dhcp-option=6,192.168.4.1
address=/#/192.168.4.1
"""

_portal_proc = None


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def _ensure_ap_configs():
    """Keep hostapd/dnsmasq configs valid even if setup_ap_install.sh predated updates."""
    for path_str, content in (
        ("/etc/hostapd/hostapd.conf", HOSTAPD_CONF),
        ("/etc/dnsmasq.conf", DNSMASQ_CONF),
    ):
        p = Path(path_str)
        try:
            if not p.exists() or p.read_text(encoding="utf-8") != content:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
        except Exception as e:
            print("[setup] could not write %s: %s" % (path_str, e))


def _ap_active():
    return _run(["systemctl", "is-active", "--quiet", "hostapd"]).returncode == 0


def start_ap():
    """Release wlan0 from NetworkManager and start hostapd + dnsmasq cleanly."""
    _ensure_ap_configs()
    _run(["rfkill", "unblock", "wifi"])
    _run(["systemctl", "stop", "dnsmasq"])
    _run(["systemctl", "stop", "hostapd"])
    _run(["nmcli", "device", "disconnect", WLAN])
    _run(["nmcli", "device", "set", WLAN, "managed", "no"])
    _run(["pkill", "-f", f"wpa_supplicant.*{WLAN}"])
    time.sleep(0.5)

    _run(["ip", "link", "set", WLAN, "up"])
    _run(["ip", "addr", "flush", "dev", WLAN])
    _run(["ip", "addr", "replace", f"{AP_IP}/24", "dev", WLAN])

    res_ap = _run(["systemctl", "start", "hostapd"])
    if res_ap.returncode != 0:
        print("[setup] hostapd start failed:", res_ap.stderr.strip())
    time.sleep(1.5)

    # Re-apply static IP after hostapd brings wlan0 into AP mode, then bind dnsmasq.
    _run(["ip", "link", "set", WLAN, "up"])
    _run(["ip", "addr", "replace", f"{AP_IP}/24", "dev", WLAN])
    res_dns = _run(["systemctl", "start", "dnsmasq"])
    if res_dns.returncode != 0:
        print("[setup] dnsmasq start failed:", res_dns.stderr.strip())


def stop_ap():
    """Stop the access point and hand wlan0 back to NetworkManager."""
    _run(["systemctl", "stop", "dnsmasq"])
    _run(["systemctl", "stop", "hostapd"])
    _run(["ip", "addr", "del", f"{AP_IP}/24", "dev", WLAN])
    _run(["nmcli", "device", "set", WLAN, "managed", "yes"])


def start_portal():
    global _portal_proc
    if _portal_proc is not None and _portal_proc.poll() is None:
        return
    _portal_proc = subprocess.Popen(
        [UVICORN, "setup_server:app", "--host", "0.0.0.0", "--port", "8081"],
        cwd=PORTAL_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def stop_portal():
    global _portal_proc
    if _portal_proc is not None and _portal_proc.poll() is None:
        _portal_proc.terminate()
        try:
            _portal_proc.wait(timeout=3)
        except Exception:
            _portal_proc.kill()
    _portal_proc = None
    _run(["pkill", "-f", "uvicorn setup_server"])


def main():
    time.sleep(GRACE_SEC)
    while True:
        if wifi.is_associated():
            if _ap_active():
                stop_portal()
                stop_ap()
                print("[setup] associated to Wi-Fi — AP + portal stopped")
        else:
            if not _ap_active():
                print("[setup] not connected to Wi-Fi — starting AP '%s' + portal" % AP_SSID)
                start_ap()
                time.sleep(1.0)
                start_portal()
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()

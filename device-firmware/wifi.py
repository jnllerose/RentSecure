#!/usr/bin/env python3
"""WiFi provisioning helpers via NetworkManager (nmcli)."""

import subprocess


def list_ssids():
    """Return a deduplicated list of nearby SSIDs (most recent first)."""
    try:
        out = subprocess.run(
            ["nmcli", "-t", "-f", "SSID", "dev", "wifi", "list"],
            capture_output=True, text=True, timeout=15,
        ).stdout
    except Exception:
        return []
    ssids = []
    seen = set()
    for line in out.splitlines():
        ssid = line.split(":", 1)[0].strip()
        if ssid and ssid not in seen:
            seen.add(ssid)
            ssids.append(ssid)
    return ssids


def connect(ssid, password=""):
    """Connect to a WiFi network. Returns (ok, message)."""
    try:
        subprocess.run(
            ["nmcli", "device", "set", "wlan0", "managed", "yes"],
            capture_output=True, text=True, timeout=5,
        )
        cmd = ["nmcli", "dev", "wifi", "connect", ssid]
        if password:
            cmd += ["password", password]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return r.returncode == 0, (r.stdout or r.stderr).strip()
    except Exception as e:
        return False, str(e)


def forget_saved_wifi():
    """Remove all saved Wi-Fi connection profiles via nmcli (for factory reset)."""
    removed = []
    try:
        out = subprocess.run(
            ["nmcli", "-t", "-f", "UUID,NAME,TYPE", "con", "show"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        for line in out.splitlines():
            parts = line.split(":")
            if len(parts) >= 3 and parts[-1] == "802-11-wireless":
                uuid = parts[0]
                name = ":".join(parts[1:-1])
                res = subprocess.run(
                    ["nmcli", "con", "delete", "uuid", uuid],
                    capture_output=True, text=True, timeout=10,
                )
                if res.returncode == 0:
                    removed.append(name or uuid)
    except Exception:
        pass
    return removed


def is_online():
    """Return True if the Pi has internet access."""
    import urllib.request
    try:
        urllib.request.urlopen("http://connectivitycheck.gstatic.com/generate_204", timeout=5)
        return True
    except Exception:
        return False


def current_ssid():
    """Return the currently connected SSID, or None."""
    try:
        out = subprocess.run(
            ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"],
            capture_output=True, text=True, timeout=10,
        ).stdout
        for line in out.splitlines():
            if line.startswith("yes:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return None


def is_associated():
    """Return True if the Pi is connected to a Wi-Fi network (any network).

    This is different from is_online(): the Pi can be associated to Wi-Fi but
    have no internet (router WAN down). We only want to re-provision when the
    Pi is NOT associated at all (saved network gone / moved homes).
    """
    return current_ssid() is not None


def get_lan_ip(iface="wlan0"):
    """Return the device's current IPv4 address on `iface`, or None."""
    try:
        out = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", iface],
            capture_output=True, text=True, timeout=5,
        ).stdout
        for part in out.split():
            if "/" in part and "." in part:
                return part.split("/", 1)[0]
    except Exception:
        pass
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=5).stdout
        for token in out.split():
            if "." in token and not token.startswith("127."):
                return token
    except Exception:
        pass
    return None

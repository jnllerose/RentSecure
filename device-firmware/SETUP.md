# Device Setup (WiFi provisioning)

The device auto-provisions Wi-Fi. Whenever it has no internet — first boot,
after moving to a new home, or after an ownership transfer — it broadcasts a
setup access point and serves a captive portal.

## How it works

1. On boot, the `rentsecure-setup` watcher (`setup_ap.py`) waits ~45 s for a
   Wi-Fi connection.
2. If the Pi is still **not connected to any Wi-Fi network**, it starts
   `hostapd` + `dnsmasq` (AP `RentSecure-Setup`) and the captive portal
   (`setup_server.py` on port 8081).
3. The user's phone connects to `RentSecure-Setup`, opens `http://192.168.4.1:8081/`,
   picks their Wi-Fi, and enters the password. The same page shows the pairing QR.
4. The portal releases the AP and connects via NetworkManager (`nmcli`).
5. Once the Pi is associated to Wi-Fi again, the watcher stops the AP + portal.

*Note:* "connected to Wi-Fi but no internet" (router WAN down) does **not**
trigger the AP — that's an internet outage, not a re-provision situation. The
watcher only broadcasts the AP when the Pi has no Wi-Fi association at all
(first boot, moved home, or the saved network is gone).

## One-time install (already run on the reference Pi)

```bash
sudo bash device-firmware/setup_ap_install.sh
```

This installs `hostapd` + `dnsmasq`, writes `/etc/hostapd/hostapd.conf` and
`/etc/dnsmasq.conf`, and enables `rentsecure-setup.service`.

## Manual run (if you prefer to test by hand)

```bash
cd device-firmware
~/RentSecure/sensor-tests/venv/bin/uvicorn setup_server:app --host 0.0.0.0 --port 8081
```

The portal exposes:

- `GET  /` — the setup page (Wi-Fi form + pairing QR)
- `GET  /api/wifi/scan` — nearby SSIDs
- `POST /api/wifi/connect` — join a Wi-Fi network (releases the AP first)
- `GET  /api/pair` — the device identity + QR code

# Device Setup (WiFi provisioning)

How a new user gets the Raspberry Pi onto their home Wi-Fi.

## Flow
1. Power on the Pi. If it has no saved Wi-Fi, it should enter **setup mode**.
2. The Pi hosts an access point **`RentSecure-Setup-XXXX`** and serves this
   captive portal on port **8081**.
3. The user's phone connects to that AP, opens `http://192.168.4.1:8081/`
   (or the portal auto-opens), picks their Wi-Fi, enters the password.
4. The Pi connects (`nmcli`), verifies internet, then leaves setup mode and
   starts monitoring.

## One-time AP setup (hostapd + dnsmasq)

```bash
sudo apt install -y hostapd dnsmasq
```

`/etc/hostapd/hostapd.conf` (AP = `RentSecure-Setup-XXXX`, no password, ch 1):
```
interface=wlan0
ssid=RentSecure-Setup
hw_mode=g
channel=1
driver=nl80211
```

`/etc/dnsmasq.conf` (serve 192.168.4.x):
```
interface=wlan0
dhcp-range=192.168.4.10,192.168.4.100,12h
```

Then start the portal:
```bash
cd device-firmware
uvicorn setup_server:app --host 0.0.0.0 --port 8081
```

In production this is started automatically by a systemd unit when the device
has no internet (a boot script checks `wifi.is_online()` and starts the AP +
portal when offline, then stops them once connected).

#!/usr/bin/env bash
#
# One-time setup for auto setup-mode (AP + captive portal when offline).
#
# Installs hostapd + dnsmasq, configures the `RentSecure-Setup` access point,
# and enables the `rentsecure-setup` watcher service. After this, the Pi
# automatically broadcasts the setup AP whenever it has no internet.
#
# Run on the Pi with:
#   sudo bash setup_ap_install.sh
#
set -e

apt-get update -y
apt-get install -y hostapd dnsmasq

# hostapd is masked by default on Raspberry Pi OS (NetworkManager conflict).
systemctl unmask hostapd

# dnsmasq is only needed for the setup AP; the watcher starts/stops it.
systemctl disable dnsmasq 2>/dev/null || true
systemctl stop dnsmasq 2>/dev/null || true

cat > /etc/hostapd/hostapd.conf <<'EOF'
interface=wlan0
ssid=RentSecure-Setup
hw_mode=g
channel=1
driver=nl80211
EOF

cat > /etc/dnsmasq.conf <<'EOF'
interface=wlan0
bind-interfaces
dhcp-range=192.168.4.10,192.168.4.100,12h
dhcp-option=3,192.168.4.1
dhcp-option=6,192.168.4.1
EOF

cp /home/adminpi/RentSecure/device-firmware/systemd/rentsecure-setup.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable rentsecure-setup.service

echo "Auto setup-mode installed. The Pi will broadcast 'RentSecure-Setup' when offline."

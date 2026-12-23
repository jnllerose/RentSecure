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
systemctl disable hostapd 2>/dev/null || true
systemctl stop hostapd 2>/dev/null || true

# dnsmasq is only needed for the setup AP; the watcher starts/stops it.
systemctl disable dnsmasq 2>/dev/null || true
systemctl stop dnsmasq 2>/dev/null || true

cat > /etc/hostapd/hostapd.conf <<'EOF'
interface=wlan0
driver=nl80211
ssid=RentSecure-Setup
hw_mode=g
channel=6
country_code=PH
ieee80211n=1
wmm_enabled=1
auth_algs=1
ignore_broadcast_ssid=0
EOF

cat > /etc/dnsmasq.conf <<'EOF'
interface=wlan0
listen-address=192.168.4.1
bind-interfaces
dhcp-authoritative
no-resolv
no-poll
dhcp-range=192.168.4.10,192.168.4.100,255.255.255.0,12h
dhcp-option=3,192.168.4.1
dhcp-option=6,192.168.4.1
address=/#/192.168.4.1
EOF

cp /home/adminpi/RentSecure/device-firmware/systemd/rentsecure-setup.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable rentsecure-setup.service

echo "Auto setup-mode installed. The Pi will broadcast 'RentSecure-Setup' when offline."

#!/usr/bin/env python3
"""WiFi setup captive portal (served while the device is in setup mode).

Run on the Pi when it has no internet yet:
    uvicorn setup_server:app --host 0.0.0.0 --port 8081

The Pi should also be hosting an access point (hostapd + dnsmasq) named
`RentSecure-Setup-XXXX` so the user's phone can reach this page. See SETUP.md.
"""

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

import pairing
import setup_ap
import wifi

app = FastAPI(title="RentSecure WiFi Setup")

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RentSecure — WiFi Setup</title>
<style>
  body { font-family: system-ui, sans-serif; background:#0f1420; color:#e6ecf5; padding:24px; max-width:420px; margin:auto; }
  h1 { font-size:20px; color:#4da3ff; }
  label { display:block; font-size:12px; color:#8fa0b8; margin:12px 0 4px; }
  select, input { width:100%; padding:9px; border-radius:6px; border:1px solid #2a3448; background:#1a2130; color:#e6ecf5; font-size:14px; }
  button { margin-top:16px; width:100%; padding:10px; border:0; border-radius:6px; background:#4da3ff; color:#00162e; font-weight:600; font-size:14px; cursor:pointer; }
  #status { margin-top:14px; font-size:13px; color:#8fa0b8; }
</style>
</head>
<body>
  <h1>RentSecure — Connect to WiFi</h1>
  <label for="ssid">Network</label>
  <select id="ssid"></select>
  <label for="pass">Password</label>
  <input id="pass" type="password" placeholder="WiFi password">
  <button onclick="connect()">Connect</button>
  <div id="status"></div>
  <hr style="border:none;border-top:1px solid #2a3448;margin:22px 0;">
  <h2 style="font-size:16px;color:#4da3ff;">Pair your device</h2>
  <p style="font-size:13px;color:#8fa0b8;">Scan this QR with the RentSecure app to register your device.</p>
  <div id="pair-qr" style="background:#fff;padding:10px;border-radius:8px;display:inline-block;"></div>
  <div id="pair-info" style="margin-top:10px;font-size:12px;color:#8fa0b8;"></div>
<script>
  async function load() {
    const d = await (await fetch('/api/wifi/scan')).json();
    const s = document.getElementById('ssid');
    s.innerHTML = '';
    d.ssids.forEach(x => { const o = document.createElement('option'); o.value = x; o.textContent = x; s.appendChild(o); });
  }
  async function connect() {
    const ssid = document.getElementById('ssid').value;
    const password = document.getElementById('pass').value;
    const st = document.getElementById('status');
    st.textContent = 'Connecting…';
    const r = await fetch('/api/wifi/connect', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({ssid, password})
    });
    const d = await r.json();
    if (!d.ok) { st.textContent = 'Error: ' + (d.error || 'failed'); return; }
    st.textContent = d.online ? 'Connected ✓ — internet reachable.' : 'Connected, but no internet yet.';
  }
  async function loadPair() {
    try {
      const d = await (await fetch('/api/pair')).json();
      document.getElementById('pair-qr').innerHTML = d.qr_svg;
      document.getElementById('pair-info').textContent =
        'device_id: ' + d.device_id + '  ·  secret: ' + d.secret;
    } catch (e) {
      document.getElementById('pair-info').textContent = 'Pairing unavailable.';
    }
  }
  load();
  loadPair();
</script>
</body>
</html>"""


class WifiConnect(BaseModel):
    ssid: str
    password: str = ""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE


@app.get("/api/wifi/scan")
def scan():
    return {"ssids": wifi.list_ssids()}


@app.post("/api/wifi/connect")
def connect(payload: WifiConnect):
    if not payload.ssid.strip():
        raise HTTPException(status_code=400, detail="ssid required")
    # Release wlan0 from the setup AP so NetworkManager can connect.
    setup_ap.stop_ap()
    ok, msg = wifi.connect(payload.ssid.strip(), payload.password)
    if not ok:
        # Restore the AP so the user can retry from the portal.
        setup_ap.start_ap()
        return JSONResponse({"ok": False, "error": msg}, status_code=400)
    return {"ok": True, "online": wifi.is_online()}


@app.get("/api/pair")
def pair():
    payload = pairing.pairing_payload()
    return {
        "device_id": payload["device_id"],
        "secret": payload["secret"],
        "qr_svg": pairing.make_qr_svg(pairing.pairing_json()),
    }

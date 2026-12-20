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
  load();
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
    ok, msg = wifi.connect(payload.ssid.strip(), payload.password)
    if not ok:
        return JSONResponse({"ok": False, "error": msg}, status_code=400)
    return {"ok": True, "online": wifi.is_online()}

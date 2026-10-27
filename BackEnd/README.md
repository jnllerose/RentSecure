# RentSecure BackEnd (FastAPI)

REST API for the RentSecure mobile app and the Orange Pi Zero 2W security device.
Data is stored in SQLite and uses the same tables and setting keys as the app's
local database, so the app can move from local-only storage to this API without
changing its data model.

## Run it

```bash
cd BackEnd
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then set DEVICE_API_KEY to a long random value
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive docs: http://localhost:8000/docs

## Connecting it

**Mobile app (Expo).** Point the app at the machine running this server:

| Where the app runs         | Base URL                          |
| -------------------------- | --------------------------------- |
| Android emulator           | `http://10.0.2.2:8000`            |
| iOS simulator / Expo web   | `http://localhost:8000`           |
| Physical phone (same Wi-Fi)| `http://<your-computer-LAN-IP>:8000` |

Example call from the app:

```ts
const API = 'http://10.0.2.2:8000';
const events = await fetch(`${API}/api/events`).then((r) => r.json());
await fetch(`${API}/api/mode`, {
  method: 'PUT',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ mode: 'Away' }),
});
```

**Orange Pi device.** Send the shared key from `.env` in the `X-API-Key` header:

```bash
# check in every ~30s; the response tells the device which mode to run in
curl -X POST http://<server>:8000/api/device/heartbeat \
  -H "X-API-Key: <DEVICE_API_KEY>" -H "Content-Type: application/json" \
  -d '{"firmware":"1.0.0"}'

# report an intrusion
curl -X POST http://<server>:8000/api/device/events \
  -H "X-API-Key: <DEVICE_API_KEY>" -H "Content-Type: application/json" \
  -d '{"type":"Intrusion","title":"Door opened","details":"Front door sensor"}'
```

## Endpoints

| Method | Path | Purpose |
| ------ | ---- | ------- |
| GET | `/health` | Liveness check |
| GET / POST / DELETE | `/api/events` | List (optional `type`, `limit`), create, clear all |
| GET / DELETE | `/api/events/{id}` | Read or delete one event |
| GET / POST | `/api/contacts` | List / add (max 5, phone 7-15 digits) |
| GET / PUT / DELETE | `/api/contacts/{id}` | Read, edit, remove |
| GET / PUT | `/api/settings` | Alert toggles and acknowledgment seconds |
| GET / PUT | `/api/mode` | Security mode: `Home`, `Away` or `null` |
| GET | `/api/device/status` | `Online` / `Offline` / `Unknown` plus last seen |
| POST | `/api/device/heartbeat` | Device check-in (API key); returns current mode |
| POST | `/api/device/events` | Device reports an event (API key) |

## Tests

```bash
pytest -q
```

## Notes

- The app endpoints have no user login yet; anyone who can reach the server can
  use them. Keep it on your LAN or add authentication before exposing it publicly.
- Set `CORS_ORIGINS` to your web origin in production instead of `*`.

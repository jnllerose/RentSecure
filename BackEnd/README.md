# RentSecure BackEnd (FastAPI)

REST API for both RentSecure Expo app copies and the Orange Pi Zero 2W security
device. It reads and writes the shared SQLite database in
`database/contacts.db`, initialized from `database/schema.sql`.

## Run it

```powershell
cd BackEnd
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Set DEVICE_API_KEY in .env to a long random value.
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive docs: http://localhost:8000/docs

By default the API creates the workspace-level `database/` folder and uses
`database/contacts.db`. The schema is applied with `CREATE TABLE IF NOT EXISTS`,
so restarting the API does not erase existing records. Set `DATABASE_PATH` in
`BackEnd/.env` to override the file location.

## Connect the Expo app

Copy the app's `.env.example` to `.env` and set `EXPO_PUBLIC_API_URL` to the
address of the machine running this server:

| Where the app runs          | Base URL |
| --------------------------- | -------- |
| Android emulator            | `http://10.0.2.2:8000` |
| iOS simulator / Expo web    | `http://localhost:8000` |
| Physical phone (same Wi-Fi) | `http://<computer-LAN-IP>:8000` |

Both the root Expo project and `FrontEnd/` use this API. Their contact, event,
settings, device-mode, and device-status screens therefore read and write the
same database as the Orange Pi API.

## Connect the Orange Pi

Send the shared key from `BackEnd/.env` in the `X-API-Key` header:

```bash
# Check in every ~30s; the response tells the device which mode to run in.
curl -X POST http://<server>:8000/api/device/heartbeat \
  -H "X-API-Key: <DEVICE_API_KEY>" -H "Content-Type: application/json" \
  -d '{"firmware":"1.0.0"}'

# Report an intrusion.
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
| GET / POST | `/api/contacts` | Search/list (`q`) / add (max 5, phone 7-15 digits) |
| GET / PUT / DELETE | `/api/contacts/{id}` | Read, edit, remove |
| GET / PUT | `/api/settings` | Alert toggles and acknowledgment seconds |
| GET / PUT | `/api/mode` | Security mode: `Home`, `Away` or `null` |
| GET | `/api/device/status` | `Online` / `Offline` / `Unknown` plus last seen |
| POST | `/api/device/heartbeat` | Device check-in (API key); returns current mode |
| POST | `/api/device/events` | Device reports an event (API key) |

## Tests

```powershell
pytest -q
```

## Notes

- The app endpoints have no user login yet; anyone who can reach the server can
  use them. Keep it on your LAN or add authentication before exposing it publicly.
- Set `CORS_ORIGINS` to your web origin in production instead of `*`.
- Contacts store only a full name and contact number, with database-managed
  creation/update timestamps. A one-time startup migration copies contacts from
  an existing `emergency_contacts` table without deleting that legacy table.

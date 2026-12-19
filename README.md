# RentSecure

RentSecure has two Expo app copies (`src/` at the repository root and
`FrontEnd/`) and a FastAPI backend. Both apps use the backend so contacts,
security events, device mode, and settings are stored in the shared SQLite
database at `database/contacts.db`.

## Start the backend

From `BackEnd/`, install the Python requirements and start the API:

```powershell
python -m pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The API creates `database/` and initializes the shared database from
`database/schema.sql` on startup. It does not erase the database on restarts.
The Orange Pi and both app copies use this same database through the API.

## Start either Expo app

Copy `.env.example` to `.env` in the app directory. Set
`EXPO_PUBLIC_API_URL` to the backend address:

- `http://localhost:8000` for web or an iOS simulator
- `http://10.0.2.2:8000` for an Android emulator
- `http://<computer-LAN-IP>:8000` for a physical phone on the same Wi-Fi

Then start Expo from the app directory:

```powershell
npx expo start
```

For backend setup and endpoint documentation, see
[BackEnd/README.md](./BackEnd/README.md).

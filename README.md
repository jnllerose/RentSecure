# RentSecure

Portable, no-drill IoT intrusion-detection and alert system for rental spaces
(Raspberry Pi 4B + FastAPI + Expo app + GSM SMS). See `docs/plan/` for the full
production plan.

## Repository layout

- `BackEnd/` — FastAPI backend (auth, contacts, events, devices, settings, S3 media).
- `src/` — Expo (React Native) mobile app.
- `device-firmware/` — Raspberry Pi edge code (sensors, detection, voice, face tools).
- `docs/` — planning and engineering documents.
- `.github/workflows/` — CI (pytest) and CD (deploy to Lightsail).

## Backend

```bash
cd BackEnd
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # set JWT_SECRET (32+ chars) and optionally DATABASE_URL
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- Defaults to SQLite; set `DATABASE_URL` to use PostgreSQL.
- Tests: `.venv/bin/pytest -q`.
- Production deploy (Docker + Postgres + nginx + S3): see `BackEnd/DEPLOY.md`.

## Mobile app

```bash
cp .env.example .env   # set EXPO_PUBLIC_API_URL to the backend address
npx expo start
```

## Device firmware

The Raspberry Pi edge code lives in `device-firmware/`. Run the sensor tests,
web dashboard, and face/person/voice tools from there:

```bash
cd device-firmware
python3 sensor_test.py                  # sensor menu
python3 web_viewer.py --port 8080       # web dashboard (camera, sensors, AI)
python3 train_face.py --help            # laptop-side face-model training
```

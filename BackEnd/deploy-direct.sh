#!/usr/bin/env bash
#
# RentSecure backend — direct (no-Docker) deployment for small Lightsail/VM.
#
# Runs PostgreSQL + a Python venv + gunicorn directly, avoiding the Docker
# daemon/containerd overhead that can overwhelm a small (512 MB–1 GB) instance.
#
# Usage (run on the server, in the repo's BackEnd directory):
#   bash deploy-direct.sh
#
set -euo pipefail

APP_DIR="$HOME/RentSecure/BackEnd"
DB_NAME=rentsecure
DB_USER=rentsecure
# Change this for production. Matches the docker-compose default for consistency.
DB_PASSWORD=rentsecure

echo "==> 1. Install system packages (PostgreSQL + Python venv)"
sudo apt-get update -y
sudo apt-get install -y postgresql python3-venv python3-pip

echo "==> 2. Start PostgreSQL"
sudo systemctl enable --now postgresql

echo "==> 3. Create database + role (idempotent)"
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='${DB_USER}'" | grep -q 1 \
  || sudo -u postgres psql -c "CREATE ROLE ${DB_USER} LOGIN PASSWORD '${DB_PASSWORD}';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1 \
  || sudo -u postgres createdb -O "${DB_USER}" "${DB_NAME}"

echo "==> 4. Create Python venv + install dependencies"
cd "$APP_DIR"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "==> 5. Write .env (secrets + database URL)"
if [ ! -f .env ]; then
  JWT_SECRET=$(openssl rand -hex 32)
  cat > .env <<EOF
DATABASE_URL=postgresql+psycopg2://${DB_USER}:${DB_PASSWORD}@localhost:5432/${DB_NAME}
JWT_SECRET=${JWT_SECRET}
CORS_ORIGINS=*
EOF
  echo "    wrote .env (JWT_SECRET generated)"
else
  echo "    .env already exists — leaving it untouched"
fi

echo "==> 6. Run database migrations"
.venv/bin/alembic upgrade head

echo "==> 7. Install + start the systemd service"
sudo tee /etc/systemd/system/rentsecure-api.service > /dev/null <<EOF
[Unit]
Description=RentSecure API
After=network.target postgresql.service
Wants=postgresql.service

[Service]
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/gunicorn app.main:app --workers 2 --worker-class uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
Restart=always
RestartSec=5
User=${USER}
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now rentsecure-api

echo "==> Done. Verifying..."
sleep 3
curl -fsS http://localhost:8000/health && echo

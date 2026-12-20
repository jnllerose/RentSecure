# RentSecure Backend — AWS Lightsail Deployment

Target: Ubuntu Lightsail instance (`ap-northeast-1`, repo already cloned).

## ⚡ Direct (no-Docker) — recommended for small instances

If the instance is too small to run Docker + Postgres comfortably (e.g. a
512 MB–1 GB Lightsail), deploy directly with:

```bash
cd ~/RentSecure/BackEnd
bash deploy-direct.sh
```

This installs PostgreSQL + a Python venv, runs `alembic upgrade head`, and
starts the API under `systemd` (`rentsecure-api`). Check it with:

```bash
curl http://localhost:8000/health
systemctl status rentsecure-api
```

To update later: `git pull` in `~/RentSecure`, then re-run
`bash deploy-direct.sh` (it re-installs deps + migrates) or manually:
`.venv/bin/alembic upgrade head && sudo systemctl restart rentsecure-api`.

---

## Docker + Compose (alternative, if the instance can handle it)

## 1. Install Docker + Compose (once)

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # then re-login
```

## 2. Configure secrets

```bash
cd RentSecure/BackEnd
cp .env.example .env
# Set JWT_SECRET to a long random value (32+ chars), e.g.:
#   openssl rand -hex 32
# Set POSTGRES_PASSWORD, CORS_ORIGINS (your app's domain).
```

`docker-compose.yml` reads `JWT_SECRET`, `POSTGRES_PASSWORD`, and `CORS_ORIGINS`
from the environment (or a `.env` in this directory).

## 3. Build & run

```bash
docker compose up -d --build
docker compose ps          # api + db should be healthy
curl http://localhost:8000/health
```

## 4. HTTPS (nginx + Let's Encrypt)

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
sudo cp nginx.conf /etc/nginx/sites-available/rentsecure
sudo ln -s /etc/nginx/sites-available/rentsecure /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

# Point your domain's A record at the instance, then:
sudo certbot --nginx -d rentsecure.example.com
```

## 5. Update (after a `git pull` on the server)

```bash
cd RentSecure/BackEnd
git pull
docker compose up -d --build
```

## Notes

- PostgreSQL data lives in the `pgdata` Docker volume; it survives container
  rebuilds. Back it up with `docker compose exec db pg_dump -U rentsecure rentsecure`.
- Set `DEVICE_OFFLINE_AFTER_SECONDS` if you want a different offline threshold.
- **S3 media:** set `S3_BUCKET` (and `S3_REGION`) in `.env` to enable presigned
  snapshot/video upload/download via `/api/uploads/presign`.

## CI/CD (optional)

The repo includes GitHub Actions:

- `.github/workflows/test.yml` — runs `pytest` on push/PR.
- `.github/workflows/deploy.yml` — on push to `main`, SSHes into the Lightsail
  instance and runs `git pull` + `docker compose up -d --build`.

Add these repository secrets: `LIGHTSAIL_HOST`, `LIGHTSAIL_USER`,
`LIGHTSAIL_SSH_KEY` (the private key). Adjust the `cd ~/RentSecure` path in
`deploy.yml` to match where the repo is cloned.

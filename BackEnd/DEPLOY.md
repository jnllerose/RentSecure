# RentSecure Backend — AWS Lightsail Deployment

Target: Ubuntu Lightsail instance (`ap-northeast-1`, repo already cloned).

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
- S3 (snapshot/video/model storage) and CI/CD (GitHub Actions → ECR/SSH) are
  follow-up Phase 3 items, not yet wired in.

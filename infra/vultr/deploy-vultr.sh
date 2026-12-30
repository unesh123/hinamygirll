#!/usr/bin/env bash
# Turnkey 24/7 HINA deployment script for Vultr Ubuntu 24.04 LTS VPS.
# Usage on the VPS (after SSHing in as root or sudo user):
#   DOMAIN="hina.yourdomain.com" REPO_BRANCH="feat/hina-upstream-integration" bash deploy-vultr.sh
# Or without a custom domain yet, use <VPS_PUBLIC_IP>.nip.io for instant free HTTPS!
set -euo pipefail

DOMAIN="${DOMAIN:-}"
API_DOMAIN="${API_DOMAIN:-}"
REPO_URL="${REPO_URL:-https://github.com/unesh123/hinamygirll.git}"
REPO_BRANCH="${REPO_BRANCH:-feat/hina-upstream-integration}"
APP_DIR="${APP_DIR:-/opt/hina}"

if [[ -z "$DOMAIN" ]]; then
  PUB_IP="$(curl -fsS https://api.ipify.org || true)"
  if [[ -n "$PUB_IP" ]]; then
    DOMAIN="app.${PUB_IP}.nip.io"
    API_DOMAIN="api.${PUB_IP}.nip.io"
    echo "[INFO] No DOMAIN supplied; using nip.io HTTPS hostnames: $DOMAIN & $API_DOMAIN"
  else
    echo "[ERR] Pass DOMAIN=app.yourdomain.com API_DOMAIN=api.yourdomain.com" >&2
    exit 1
  fi
fi
API_DOMAIN="${API_DOMAIN:-api.${DOMAIN#app.}}"

echo "[1/7] Installing system deps (Docker, Caddy, UFW, Node 20, Python 3)..."
apt-get update -y
apt-get install -y ca-certificates curl gnupg git ufw debian-keyring debian-archive-keyring apt-transport-https

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

if ! command -v caddy >/dev/null 2>&1; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  apt-get update -y && apt-get install -y caddy
fi

if ! command -v node >/dev/null 2>&1; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
  apt-get install -y nodejs
fi

echo "[2/7] Configuring firewall (allow SSH 22, HTTP 80, HTTPS 443)..."
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "[3/7] Fetching HINA repo into $APP_DIR ($REPO_BRANCH)..."
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" fetch --all
  git -C "$APP_DIR" checkout "$REPO_BRANCH"
  git -C "$APP_DIR" pull --ff-only origin "$REPO_BRANCH" || true
else
  git clone --branch "$REPO_BRANCH" "$REPO_URL" "$APP_DIR"
fi

echo "[4/7] Preparing secure env file (never committed)..."
mkdir -p "$APP_DIR/apps/api" /srv/hina-web
ENV_FILE="$APP_DIR/apps/api/.env.local"
if [[ ! -f "$ENV_FILE" ]]; then
  cat > "$ENV_FILE" <<EOF
# Populate your real keys privately on the VPS (chmod 600).
HINAA_ENV=production
DATABASE_URL=postgresql://hina:CHANGE_ME_DB_PASSWORD@postgres:5432/hina
REDIS_URL=redis://redis:6379/0
HINAA_ENABLED_PROVIDERS=xkiro,adaptionlabs,databricks,gemini
HINAA_VISIBLE_PROVIDERS=xkiro,adaptionlabs,databricks,gemini
ALLOWED_ORIGINS=https://${DOMAIN}
# Add your keys below:
# XKIRO_API_KEY=
# ADAPTIONLABS_API_KEY=
# OPENAI_API_KEY=
# GEMINI_API_KEY=
# ELEVENLABS_API_KEY=
# CLERK_SECRET_KEY=
EOF
  chmod 600 "$ENV_FILE"
  echo "[ACTION REQUIRED] Created $ENV_FILE — fill in real DB password & API keys, then re-run docker compose."
fi

echo "[5/7] Building apps/web-v2 static bundle pointing at https://$API_DOMAIN ..."
VITE_HINA_API_URL="https://${API_DOMAIN}" npm --prefix "$APP_DIR/apps/web-v2" ci
VITE_HINA_API_URL="https://${API_DOMAIN}" npm --prefix "$APP_DIR/apps/web-v2" run build
rm -rf /srv/hina-web/*
cp -r "$APP_DIR/apps/web-v2/dist/"* /srv/hina-web/

echo "[6/7] Configuring Caddy automatic HTTPS reverse proxy (SSE-safe)..."
cat > /etc/caddy/Caddyfile <<EOF
${API_DOMAIN} {
    encode gzip zstd
    reverse_proxy 127.0.0.1:8000 {
        flush_interval -1
        header_up X-Real-IP {remote_host}
    }
    request_body {
        max_size 250MB
    }
}

${DOMAIN} {
    encode gzip zstd
    root * /srv/hina-web
    try_files {path} /index.html
    file_server
}
EOF
systemctl enable --now caddy
systemctl reload caddy

echo "[7/7] Starting production Docker Compose stack (Postgres + Redis + API)..."
if [[ -f "$APP_DIR/infra/docker/docker-compose.prod.yml" ]]; then
  echo "[INFO] Review $ENV_FILE (especially DB password & API keys), then run:"
  echo "  cd $APP_DIR && docker compose -f infra/docker/docker-compose.prod.yml up -d --build"
  echo "  curl -fsS https://${API_DOMAIN}/api/health"
fi

echo "[DONE] Base VPS provisioned!"
echo "  Frontend URL : https://${DOMAIN}"
echo "  API URL      : https://${API_DOMAIN}/api/health"
echo "  Secrets file : ${ENV_FILE} (chmod 600)"

# Launch HINA 24/7 on Vultr ($300 Credit Guide)

This deploys HINA as an **always-on, multi-device HTTPS platform** with Docker sandboxes, PostgreSQL, Redis, and Caddy SSL — so you never have to keep your laptop running.

## 1. Recommended Vultr Server (Save Your $300 Credit!)
Do **not** launch a `$2+/hr` GPU instance as your main always-on server (it would drain $300 in ~5–6 days). Use:
- **Type:** Cloud Compute → **High Frequency** (or Regular Performance)
- **Location:** **Singapore (`sgp`)** or **Mumbai (`bom`)** (lowest latency for Nepal)
- **OS:** **Ubuntu 24.04 LTS x64**
- **Plan:** **4 vCPU / 8 GB RAM / 128–256 GB NVMe** (`~$48/mo` → **$300 covers ~5–6 months 24/7!**)
- **Security:** Add your **SSH Public Key** (`ssh-keygen -t ed25519` on your PC if you don't have one). Never share root passwords in chat.
- **Extras:** Turn on **Auto Backups** only if needed (optional).

## 2. Optional GPU Worker (Only When Needed)
Later, if you want self-hosted **Flux / ComfyUI / Wan video / MuseTalk lip-sync / Ollama uncensored models**:
- Spin up a **Vultr Cloud GPU** (A10G / L40S) **on-demand**, connect it over a private VPC IP to your main always-on server, and **stop/destroy** it when idle.

## 3. Push Your Local Branch to GitHub First
From your local machine (only after you confirm you want to push):
```bash
git push -u origin feat/hina-upstream-integration
```
*(If your repo is private, create a fine-grained read-only GitHub Deploy Key on Vultr.)*

## 4. Deploy HINA on the Vultr VPS
SSH into your new Vultr server:
```bash
ssh root@YOUR_VPS_IP
```
Run the turnkey provisioning script:
```bash
curl -fsSL https://raw.githubusercontent.com/unesh123/hinamygirll/feat/hina-upstream-integration/infra/vultr/deploy-vultr.sh -o deploy-vultr.sh
# Use your own domain OR leave blank for instant free <IP>.nip.io HTTPS!
DOMAIN="app.YOUR_DOMAIN.com" API_DOMAIN="api.YOUR_DOMAIN.com" bash deploy-vultr.sh
```
*(If you use a custom domain, add two DNS `A` records pointing `app` and `api` to `YOUR_VPS_IP` first — Caddy issues free automatic SSL certificates automatically!)*

## 5. Add Your Secrets Privately & Start the Stack
```bash
nano /opt/hina/apps/api/.env.local   # fill DB password + active API keys
chmod 600 /opt/hina/apps/api/.env.local
cd /opt/hina
docker compose -f infra/docker/docker-compose.prod.yml up -d --build
```
Verify live health from any phone or laptop:
```bash
curl -fsS https://api.YOUR_DOMAIN.com/api/health
```

## 6. Post-Launch Checklist
- [ ] Apply database schema (`infra/postgres/schema.sql`) on Postgres.
- [ ] Verify multi-device login (`CLERK_SECRET_KEY` + frontend publishable key).
- [ ] Confirm SSE streaming works smoothly without buffering (`flush_interval -1` in Caddy).
- [ ] Enable billing alerts inside Vultr Console so your $300 credit never unexpectedly overruns.
- [ ] Rotate any API key that was ever pasted into chat before placing it in `/opt/hina/apps/api/.env.local`.

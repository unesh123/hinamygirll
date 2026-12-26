# Step-by-Step Docker Desktop Setup Guide for HINA (Windows + RTX 4060)

Everything inside `HINAMYGIRL` is already wired for Docker:
- Sandbox isolation adapter: `apps/api/hinaa_api/sandbox/docker_adapter.py` (default image `python:3.11-slim`, non-root `1000:1000`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--network=none` by default, memory/PID limits).
- Local Compose stack (API + Postgres + Web): `compose.yaml`
- Multi-process Compose stack (API + Worker + Redis + Web): `deploy/compose/docker-compose.yml`
- Docker binary already installed at: `C:\Program Files\Docker\Docker\resources\bin\docker.exe`

---

## Step 1 — Start Docker Desktop on Windows
1. Open the Start Menu and launch **Docker Desktop**.
2. Wait until the bottom-left status badge turns green (**Engine running**).
3. If Docker Desktop asks about WSL 2:
   - Open PowerShell **as Administrator** and run:
     ```powershell
     wsl --update
     ```
   - Restart Docker Desktop.

## Step 2 — Enable WSL 2 + Recommended Resource Limits
In Docker Desktop → **Settings**:
1. **General** → check **Use the WSL 2 based engine**.
2. **Resources → WSL Integration** → turn ON integration for your default distro (if you have Ubuntu/WSL installed).
3. **Resources → Advanced** (if shown):
   - Recommended for your laptop: **Memory: 8 GB** (leave RAM for Vite/Python/Chrome), **CPUs: 4–6**, **Disk image limit: 40 GB+**.
4. **General** → optional: check **Start Docker Desktop when you sign in**.
5. Click **Apply & Restart**.

## Step 3 — Verify Docker Engine & GPU Pass-Through
Run in a normal PowerShell window:
```powershell
docker info --format "{{.ServerVersion}}"
docker run --rm hello-world
```
Optional — verify your **RTX 4060** inside Docker:
```powershell
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```
*(If `--gpus all` fails, update your NVIDIA Game Ready / Studio driver on Windows and restart Docker Desktop.)*

## Step 4 — Pre-pull HINA's Hardened Sandbox Image
HINA's `DockerContainerAdapter` (`apps/api/hinaa_api/sandbox/docker_adapter.py`) runs untrusted agent commands inside `python:3.11-slim` with zero network and dropped capabilities. Pre-pull it once so agent commands start instantly:
```powershell
docker pull python:3.11-slim
```
Smoke-test the exact security flags HINA uses:
```powershell
docker run --rm --memory=512m --pids-limit=64 --security-opt=no-new-privileges --cap-drop=ALL --network=none -u 1000:1000 python:3.11-slim python3 -c "print('HINA_SANDBOX_OK')"
```
Expected output:
```text
HINA_SANDBOX_OK
```

## Step 5 — Run HINA's Full Stack in Docker (Optional)
You currently run `uvicorn` (`:8000`) and Vite (`:5174`) directly on Windows, which is fastest for live HMR development. Whenever you want to run the containerized stack:

- **Option A — API + Postgres 16 + Web (`compose.yaml`, dev/mock mode):**
  ```powershell
  docker compose up --build
  # Open http://localhost:8080 (API on http://127.0.0.1:8000)
  ```
- **Option B — API + Background Worker + Redis + Web (`deploy/compose/docker-compose.yml`):**
  ```powershell
  docker compose -f deploy/compose/docker-compose.yml up --build
  # Open http://localhost:3000 (API on http://127.0.0.1:8000, Redis on 6379)
  ```

To stop and clean up containers (keeps named volumes):
```powershell
docker compose down
```

## Step 6 — Troubleshooting
| Symptom | Fix |
| --- | --- |
| `open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified` | Docker Desktop is not running yet. Launch it from the Start Menu and wait for green **Engine running**. |
| `WSL 2 installation is incomplete` | Run `wsl --update` in Admin PowerShell, then reboot. |
| Port `8000` already in use | Stop the local `uvicorn` dev server before running `docker compose up`, since both bind port `8000`. |
| Sandbox returns `Security Policy Violation` | Expected protection! HINA blocks `--privileged`, `docker.sock` mounts, and host root (`C:\`) mounts by design. |

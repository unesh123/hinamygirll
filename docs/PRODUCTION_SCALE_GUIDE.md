# HINA Production Scale & Launch Guide (100,000+ / 1 Lakh+ Users)

## Included Infrastructure Templates
- **PostgreSQL 16 + pgvector schema:** [schema.sql](file:///c:/Users/unesh/OneDrive/all%20my%20cloud%20stroge/Desktop/APPS/HINAMYGIRL/infra/postgres/schema.sql) — replaces local JSON/SQLite stores with pooled multi-tenant tables (`tenants`, `users`, `conversations`, `messages`, `director_runs`, `background_jobs`, `memories`, `resources`, `usage_ledger`).
- **Containerized stateless API:** [Dockerfile.api](file:///c:/Users/unesh/OneDrive/all%20my%20cloud%20stroge/Desktop/APPS/HINAMYGIRL/infra/docker/Dockerfile.api) (`UID 1000`, `ffmpeg`, `/api/health` check).
- **Production Compose reference:** [docker-compose.prod.yml](file:///c:/Users/unesh/OneDrive/all%20my%20cloud%20stroge/Desktop/APPS/HINAMYGIRL/infra/docker/docker-compose.prod.yml) (multi-replica API + Postgres/pgvector + Redis + resource limits; inject secrets exclusively through your cloud Secret Manager).
- **CI Pipeline:** [ci.yml](file:///c:/Users/unesh/OneDrive/all%20my%20cloud%20stroge/Desktop/APPS/HINAMYGIRL/infra/github-actions/ci.yml) (`pytest`, `tsc --noEmit`, `vite build`, `gitleaks`).

## New Platform APIs Built Into `apps/api`
| Endpoint | Purpose |
|---|---|
| `POST /api/v1/build/scaffold` | Generates a full multi-file React + Vite + TS + FastAPI + SQLite + `pytest` + `Dockerfile` project inside `Persistent Computer` (`scaffold_fullstack_app` Director tool). |
| `POST /api/v1/queue/jobs` | Enqueues async background work (`render_motion_mp4`, `verify_visual`, `scaffold_fullstack`) with per-user concurrency caps and restart recovery. |
| `GET /api/v1/queue/jobs/{id}/events` | SSE progress stream for queued background jobs. |
| `GET /api/v1/queue/jobs/{id}/artifact` | Downloads verified job output (e.g. `bt709` MP4). |
| `GET /api/v1/deploy/providers` | Honest readiness check for Cloudflare Pages, Vercel, and GitHub Repo/PR (key names only). |
| `POST /api/v1/deploy/preview` | Deterministic dry-run bundle manifest (`live=true` fails closed `503` without credentials). |

## Required External Provisioning Before Serving 1 Lakh+ Users
1. **Managed Postgres + PgBouncer** (Supabase / Neon / RDS) + daily PITR backups.
2. **Managed Redis** (Upstash / ElastiCache) for Celery/ARQ workers + per-user rate limits & credit budgets.
3. **Cloudflare R2 / S3 + CDN** for user uploads, rendered MP4s, and workspace snapshots.
4. **Firecracker MicroVM Sandbox** (E2B / Fly Machines / Modal) for untrusted user-generated code execution.
5. **Cloud Auth & Secrets** (Clerk/Auth0 JWT + KMS/Vault Secret Manager + Cloudflare WAF).
6. **Observability** (Sentry + OpenTelemetry/Grafana + Langfuse/Helicone for LLM cost/latency).

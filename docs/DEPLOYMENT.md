# Deployment Guide (Local Production Compose & Cloud Plan)

> **Important Distinction:** Current deployment verification covers a **local production Docker Compose stack** (`docker-compose.prod.yml` bound to `127.0.0.1:8000`). The application is **not** publicly deployed yet; public cloud provisioning, managed TLS, and final frontend CORS domain configuration occur in Section H.

## 1. Local Production Docker Setup

### Build & Configuration Files

- **Production Image ([Dockerfile](../Dockerfile)):** Multi-stage `python:3.12-slim` build installing CPU-only `torch==2.15.0` + `backend/requirements.txt` into `/opt/venv`, copying `backend/app`, `backend/alembic`, and `backend/alembic.ini`, running as non-root `appuser` (UID/GID `10001`), and launching `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers`.
- **Production Compose ([docker-compose.prod.yml](../docker-compose.prod.yml)):**
  - `postgres` (`postgres:16`): internal `rag_prod_network` only (no host ports), `512m` RAM, `1.0` CPU, `128` PIDs, `pg_isready` healthcheck, `postgres_prod_data` volume.
  - `qdrant` (`qdrant/qdrant:v1.18.2`): internal `rag_prod_network` only (no host ports), `1g` RAM, `1.0` CPU, `128` PIDs, TCP `:6333` healthcheck, `qdrant_prod_data` volume.
  - `migrate` (`rag-notebook-backend:prod`): one-shot service (`restart: "no"`) running `alembic upgrade head` after `postgres` is healthy.
  - `backend` (`rag-notebook-backend:prod`): starts only after `postgres` (`service_healthy`), `qdrant` (`service_healthy`), and `migrate` (`service_completed_successfully`); `2g` RAM, `2.0` CPU, `128` PIDs; mounts `backend_prod_uploads` at `/app/uploads`; binds `${BACKEND_BIND_HOST:-127.0.0.1}:${BACKEND_PORT:-8000}:8000`; healthcheck calls `/api/v1/health/ready`.
  - All services use `no-new-privileges:true` and `json-file` log rotation (`max-size: "10m"`, `max-file: "3"`).

### Secret Generation & `.env.prod`

Copy [`.env.prod.example`](../.env.prod.example) to `.env.prod` (git-ignored) and replace placeholders. Generate strong `SECRET_KEY` (`>= 32` chars) and `POSTGRES_PASSWORD` values:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

In `ENVIRONMENT=production`, `validate_runtime_settings()` fails closed on startup if `DEBUG=true`, `SECRET_KEY` is `<32` chars or contains placeholder text, `DATABASE_URL` points to dev/test DBs (`rag_notebook`, `rag_notebook_test`), `QDRANT_URL` points to `localhost` (unless `ALLOW_INSECURE_CORS_LOCALHOST=true`), or `BACKEND_CORS_ORIGINS` contains `*`, `http://`, or `localhost`.

### Commands

```powershell
docker compose -f docker-compose.prod.yml --env-file .env.prod config --quiet
docker compose -f docker-compose.prod.yml --env-file .env.prod build backend
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --wait
docker compose -f docker-compose.prod.yml --env-file .env.prod ps -a
```

## 2. Public Cloud Hosting & Backup Plan (Section H)

Full evaluation and trade-offs are documented in [section_e_production_readiness.md](../backend/reports/section_e_production_readiness.md).

- **Recommended Topology:** Vercel (Next.js frontend) + Render Docker Web Service (`>= 2 GB RAM` for `all-MiniLM-L6-v2` + PyTorch CPU, pre-deploy `alembic upgrade head`) + Managed PostgreSQL + Qdrant Cloud (`QDRANT_URL` + `QDRANT_API_KEY`) + private S3/Cloudflare R2 bucket (once multi-instance scaling or ephemeral PaaS disk requires it).
- **HTTPS & CORS:** Terminate TLS at the managed hosting edge (`--proxy-headers` enabled on Uvicorn) and set `BACKEND_CORS_ORIGINS=["https://<your-vercel-domain>"]` with `ALLOW_INSECURE_CORS_LOCALHOST=false`.
- **Backups:** Managed daily PostgreSQL snapshots + Qdrant Cloud collection snapshots + S3/R2 bucket versioning; reconcile any timestamp drift between DB deletions and Qdrant snapshots on restore.

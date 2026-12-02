# Section E — Production Deployment Readiness Report

**Project:** RAG Notebook Lite  
**Branch:** `main`  
**Base Checkpoint:** `692504b` (`feat(security): complete security and reliability hardening`)  
**Report Date:** 2026-12-02  

---

## A. Initial Audit (Step 0)

| Requirement | Existing Implementation (Before Section E) | Gap Identified | Action Taken |
|---|---|---|---|
| **E1: Production Docker Compose & Hardening** | `docker-compose.prod.yml` (`name: rag_notebook_prod`), internal `rag_prod_network`, multi-stage `Dockerfile`, non-root `appuser` (UID `10001`), no host ports on `postgres`/`qdrant`, `restart: unless-stopped`, `service_healthy` deps | No CPU/memory/PID resource limits; no Docker log rotation; `qdrant/qdrant:latest` unpinned; inline `alembic upgrade head && exec uvicorn` in `backend`; `0.0.0.0:8000` default host binding; no `no-new-privileges`; `backend/Dockerfile` out of sync with root `Dockerfile` | Added `mem_limit`, `cpus`, `pids_limit`, `json-file` log rotation, `no-new-privileges:true`, pinned `qdrant/qdrant:v1.18.2`, separated one-shot `migrate` service, defaulted host bind to `127.0.0.1`, added `--proxy-headers`, synced `backend/Dockerfile` |
| **E2: Production Env & Secret Management** | `.gitignore` ignores `.env`/`.env.*` and tracks `.env.prod.example`; `_get_secret_key()` fails closed on empty `SECRET_KEY` | No `ENVIRONMENT` / `DEBUG` flags; no startup validation rejecting `DEBUG=True`, `<32`-char/placeholder `SECRET_KEY`, or missing DB/Qdrant settings in production; `.env.prod.example` omitted env/Qdrant/resource vars; `VectorStore` did not pass `QDRANT_API_KEY` | Added `ENVIRONMENT`, `DEBUG`, `LOG_LEVEL`, `UPLOAD_DIR`, `QDRANT_API_KEY`, `ALLOW_INSECURE_CORS_LOCALHOST`, and startup `validate_runtime_settings()`; updated `.env.prod.example`; wired `QDRANT_API_KEY` in `VectorStore` |
| **E3: Dev & Prod Isolation** | Separate Compose project (`rag_notebook_prod`), separate volumes (`rag_notebook_*_prod_data`, `rag_notebook_backend_prod_uploads`), internal network | No production config guard preventing accidental connection to dev/test Postgres (`rag_notebook`, `rag_notebook_test`) or local dev Qdrant (`localhost:6333`) | `validate_runtime_settings()` fails closed in `production` if `DATABASE_URL` targets `rag_notebook`/`rag_notebook_test` or `QDRANT_URL` targets `localhost`/`127.0.0.1` (unless explicit local override) |
| **E4: CORS & Secure HTTPS Communication** | `CORSMiddleware` reading `settings.BACKEND_CORS_ORIGINS` with `allow_credentials=True` | Allowed `*` wildcard with credentials, malformed URLs, HTTP/localhost origins in `production`, and wildcard `allow_methods`/`allow_headers`; no defensive HTTP security headers; Uvicorn lacked `--proxy-headers` | Added `validate_cors_origins()`, narrowed `allow_methods` and `allow_headers`, added `SecurityHeadersMiddleware`, added `--proxy-headers`, documented managed TLS termination |
| **E5: File Storage & Data Persistence** | Local UUID PDFs under `UPLOAD_DIR = Path("uploads")` mounted to `backend_prod_uploads` volume (`/app/uploads`); `source.file_path` in PostgreSQL; quarantine-then-delete + Qdrant cleanup | `UPLOAD_DIR` hardcoded to relative `"uploads"` instead of `settings.UPLOAD_DIR`; S3 object storage planned in `TECH_STACK.MD` not yet provisioned (`boto3` not installed) | Made `UPLOAD_DIR` configurable via `settings.UPLOAD_DIR`; documented S3-compatible privacy, encryption, lifecycle, and deployment-dependent adapter strategy without adding cloud dependencies |
| **E6: Health Checks & Safe Startup** | `/api/v1/health` returned `{"status": "ok"}`; `docker-compose.prod.yml` ran `alembic upgrade head && exec uvicorn` | `/api/v1/health` was liveness-only (no PostgreSQL or Qdrant check); inline migration risked concurrent runs across workers/restarts | Kept `/api/v1/health` liveness and added `/api/v1/health/ready` probing DB (`SELECT 1`) + Qdrant (`get_collections()`) without secret leaks; switched Compose healthcheck to `/api/v1/health/ready` and moved migrations to one-shot `migrate` service |
| **E7: Logging, Dependency Audit & Resource Limits** | Structured JSON stdout logging with secret redaction and `request_id`; Section D limits (`200` pages, `2M` chars, `30s`, `2` concurrent tasks, `1 MiB` JSON) | `setup_logging()` hardcoded `INFO`; Compose lacked container limits/log rotation; OSV scan of `backend/requirements.txt` found 6 vulnerable packages (`python-jose` CRITICAL, `ecdsa` HIGH, `pyasn1` HIGH, `pypdf` HIGH/MOD, `dnspython` HIGH, `opentelemetry-api` MOD) | Wired `settings.LOG_LEVEL` into `setup_logging()`; replaced `python-jose` (and removed `ecdsa`/`rsa`/`pyasn1`) with `PyJWT==2.15.1`; upgraded `pypdf==7.2.0`, `dnspython==2.9.2`, `opentelemetry-api==1.45.3`; re-verified 0 OSV hits |
| **E8: Hosting & Backup/Recovery Plan** | High-level direction in `TECH_STACK.MD` only | No evaluated hosting comparison, single recommendation, or backup/recovery procedure | Documented hosting comparison, recommended stack, and backup/recovery sequence below |

---

## B. Changes Implemented

- `backend/app/core/config.py`: Added `ENVIRONMENT`, `DEBUG`, `LOG_LEVEL`, `UPLOAD_DIR`, `QDRANT_API_KEY`, `ALLOW_INSECURE_CORS_LOCALHOST`, `validate_cors_origins()`, and `validate_runtime_settings()` (fail-closed checks for production secrets, CORS, `DEBUG`, and dev/test DB/Qdrant isolation).
- `backend/app/core/security.py` & `backend/tests/test_rate_limit.py`: Switched JWT signing/verification from `python-jose` (`JWTError`) to `PyJWT` (`PyJWTError`), eliminating unfixed upstream `python-jose` / `ecdsa` advisories while preserving HS256 enforcement.
- `backend/app/core/logger.py`: Updated `setup_logging()` to apply `settings.LOG_LEVEL`.
- `backend/app/rag/vector_store.py`: Passed optional `QDRANT_API_KEY` from `settings` into `QdrantClient` for managed Qdrant Cloud support.
- `backend/app/services/source_service.py`: Bound `UPLOAD_DIR = Path(settings.UPLOAD_DIR)` cleanly.
- `backend/app/api/routes/health.py`: Retained `GET /api/v1/health` liveness and added `GET /api/v1/health/ready` checking PostgreSQL (`SELECT 1`) and Qdrant (`get_collections()`) with `200`/`503` responses and zero secret/exception leakage.
- `backend/app/main.py`: Added FastAPI `lifespan` invoking `validate_runtime_settings(settings)`, validated explicit `CORSMiddleware` origins/methods/headers, and added `SecurityHeadersMiddleware` (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`).
- `backend/requirements.txt`: Removed `python-jose==3.5.0`, `ecdsa==0.19.2`, `rsa==4.9.1`, `pyasn1==0.6.4`; added `PyJWT==2.15.1`; upgraded `pypdf==7.2.0`, `dnspython==2.9.2`, `opentelemetry-api==1.45.3`.
- `Dockerfile` & `backend/Dockerfile`: Added `--proxy-headers` to `uvicorn` `CMD` and synced CPU-only `torch==2.15.0` installation in `backend/Dockerfile`.
- `docker-compose.prod.yml`: Pinned `qdrant/qdrant:v1.18.2`, extracted one-shot `migrate` service (`restart: "no"` + `service_completed_successfully`), switched `backend` healthcheck to `/api/v1/health/ready`, defaulted `BACKEND_BIND_HOST` to `127.0.0.1`, added `json-file` log rotation (`10m` x `3`), `no-new-privileges:true`, CPU/memory/PID limits, and full production env passthrough.
- `.env.prod.example`: Updated template with `ENVIRONMENT`, `DEBUG`, `LOG_LEVEL`, `QDRANT_URL`/`QDRANT_API_KEY`/`QDRANT_COLLECTION`, `BACKEND_BIND_HOST`, `UPLOAD_DIR`, `ALLOW_INSECURE_CORS_LOCALHOST`, Section D resource bounds, and secret-generation instructions (placeholders only).
- `backend/tests/test_production_readiness.py`: Added 5 automated unit/integration tests covering CORS rejection rules, production fail-closed startup checks, security headers, `/api/v1/health/ready` `200`/`503` behavior without secret leaks, and `QDRANT_API_KEY` forwarding.

---

## C. Production Readiness Checklist

| Requirement | Status | Evidence |
|---|---|---|
| Production Compose | Implemented | [docker-compose.prod.yml](file:///c:/Projects_web-dev/rag_notebook/docker-compose.prod.yml); `docker compose config --quiet` exit `0`; stack started healthy |
| Strong secrets | Implemented | `validate_runtime_settings()` in [config.py](file:///c:/Projects_web-dev/rag_notebook/backend/app/core/config.py); `.env.prod.example`; `test_runtime_settings_fail_closed_in_production` |
| DB/Qdrant isolation | Implemented | Isolated volumes/DB/collection in `docker-compose.prod.yml`; `validate_runtime_settings()` blocks `rag_notebook`/`rag_notebook_test` & `localhost` Qdrant in `production` |
| Production CORS | Implemented (Domain pending) | `validate_cors_origins()` in [config.py](file:///c:/Projects_web-dev/rag_notebook/backend/app/core/config.py); tightened `CORSMiddleware` in [main.py](file:///c:/Projects_web-dev/rag_notebook/backend/app/main.py); tests pass; real domain awaiting Section G/H |
| HTTPS readiness | Partial (Deployment-dependent) | `--proxy-headers` in [Dockerfile](file:///c:/Projects_web-dev/rag_notebook/Dockerfile); HTTPS `BACKEND_CORS_ORIGINS` enforcement; security headers; managed TLS applied on actual hosting deploy |
| Persistent file storage | Partial (S3 deployment-dependent) | Local `backend_prod_uploads` volume (`/app/uploads`) configured via `UPLOAD_DIR`; S3-compatible object storage documented for multi-instance cloud deploy |
| Health checks | Implemented | `/api/v1/health` + `/api/v1/health/ready` in [health.py](file:///c:/Projects_web-dev/rag_notebook/backend/app/api/routes/health.py); verified HTTP `200` in Compose & integration tests |
| Safe migrations | Implemented | One-shot `migrate` service (`alembic upgrade head`, `restart: "no"`, `service_completed_successfully`) in `docker-compose.prod.yml`; verified `Exited (0)` |
| Log rotation | Implemented | `json-file` (`max-size: "10m"`, `max-file: "3"`) verified via `docker inspect` on all running prod containers |
| Resource limits | Implemented | Section D PDF/JSON/concurrency bounds + container `cpus`/`mem_limit`/`pids_limit` (`postgres` `512m`, `qdrant` `1g`, `migrate` `512m`, `backend` `2g`) verified via `docker inspect` |
| Dependency audit | Implemented | OSV PyPI batch audit on 43 pinned runtime packages in `backend/requirements.txt`: **0 vulnerabilities** after upgrading `pypdf`/`dnspython`/`opentelemetry-api` & switching to `PyJWT` |
| Hosting decision | Completed | Evaluated options and recommended single-stack topology in Section E below |
| Backup and recovery | Partial (Provider-dependent) | Documented PostgreSQL, Qdrant snapshot, upload storage, and env recovery procedures below; automated cloud backups require Section H provisioning |

---

## D. Verification Evidence

### 1. Dependency Security Audit (OSV PyPI Database, 2026-12-02)

- **Tool used:** OSV API (`https://api.osv.dev/v1/querybatch` & `/v1/vulns/<id>`) against `backend/requirements.txt` + `pip check`.
- **Initial scan (46 packages before fixes — 6 flagged packages):**
  - `python-jose==3.5.0`: `GHSA-3qf3-8w2g-rqmx` (**CRITICAL**, DER public-key algorithm confusion bypass; no upstream fix).
  - `ecdsa==0.19.2`: `GHSA-wj6h-64fc-37mp` (**HIGH**, Minerva P-256 timing attack; no upstream fix).
  - `pyasn1==0.6.4`: `GHSA-2qm8-x737-gmw5`, `GHSA-9m75-vc3g-4x39`, `GHSA-fm9c-5rcf-2q5p`, `GHSA-mm57-4v3p-rchx` (**HIGH**, ASN.1/BER/DER quadratic DoS; fixed in `0.6.5`).
  - `pypdf==6.13.2`: 55 OSV advisories incl. `GHSA-w23x-9jrw-r45c` (**HIGH**, memory exhaustion in page labels; fixed in `6.19.0`), `GHSA-cgf9-327m-v77c` (**MODERATE**, stream parsing memory; fixed in `6.21.0`), `GHSA-jm82-fx9c-mx94` (**MODERATE**, stream limits; fixed in `6.13.3`).
  - `dnspython==2.8.0`: `GHSA-45c3-73f7-pv4m`, `GHSA-vvf4-9x63-8xvv` (**HIGH**, CPU/memory DoS; fixed in `2.9.2`).
  - `opentelemetry-api==1.45.0`: `GHSA-mf5v-w3w3-f6cg`, `GHSA-xcq7-p3pf-p88h` (**MODERATE**, traceparent/tracestate DoS; fixed in `1.45.2`).
- **Fixes applied:** Removed `python-jose`, `ecdsa`, `rsa`, `pyasn1`; installed `PyJWT==2.15.1`, `pypdf==7.2.0`, `dnspython==2.9.2`, `opentelemetry-api==1.45.3`.
- **Post-fix scan:** `OSV Total queried: 43 Vuln hits: 0 []`; `pip check` -> `No broken requirements found.`
- **Note:** `backend/requirements.txt` contains runtime packages; dev-only `backend/requirements-dev.txt` (`pytest`, `reportlab`, `iniconfig`, `pluggy`) and stale legacy root `requirements.txt` (unused by Docker builds) are excluded from the runtime container image via `.dockerignore`.

### 2. Docker Compose & Container Verification

- `docker compose -f docker-compose.prod.yml --env-file .env.prod config --quiet` -> exit code `0`.
- `docker compose -f docker-compose.prod.yml --env-file .env.prod build backend` -> built `rag-notebook-backend:prod` (`torch==2.15.0+cpu`, `PyJWT==2.15.1`, `pypdf==7.2.0`) cleanly (`exit 0`).
- `docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --wait`:
  - `rag_notebook_postgres_prod`: `Up (healthy)`, `5432/tcp` internal only, `mem=512 MiB`, `cpus=1.0`, `pids=128`, `no-new-privileges:true`, `json-file (10m x 3)`.
  - `rag_notebook_qdrant_prod`: `Up (healthy)` (`qdrant/qdrant:v1.18.2`), `6333-6334/tcp` internal only, `mem=1 GiB`, `cpus=1.0`, `pids=128`, `no-new-privileges:true`, `json-file (10m x 3)`.
  - `rag_notebook_migrate_prod`: `Exited (0)` cleanly before `backend` started.
  - `rag_notebook_backend_prod`: `Up (healthy)`, bound to `127.0.0.1:8000->8000/tcp`, non-root `uid=10001(appuser)`, `mem=2 GiB`, `cpus=2.0`, `pids=128`, `no-new-privileges:true`, `json-file (10m x 3)`.
- Live container HTTP checks:
  - `GET http://127.0.0.1:8000/api/v1/health` -> `HTTP 200 {"status":"ok"}` with `x-content-type-options: nosniff`, `x-frame-options: DENY`, `referrer-policy: strict-origin-when-cross-origin`, `x-request-id`.
  - `GET http://127.0.0.1:8000/api/v1/health/ready` -> `HTTP 200 {"status":"ok","checks":{"database":"ok","qdrant":"ok"}}`.

### 3. Automated Test Suite Results

- **Level 1 (Focused Section E + Auth/Security/PDF):** `pytest tests/test_production_readiness.py tests/test_health.py tests/test_auth.py tests/test_security.py tests/test_rate_limit.py tests/test_document_processor.py -v --tb=short` -> `30 passed, 10 warnings in 29.29s`.
- **Level 3 (Complete Backend Regression Suite):** `pytest -v --tb=short` (in `backend/`, with `pytest.ini` `addopts = -m "not eval_judge"` excluding 1 opt-in live LLM-judge test) -> **`265 passed, 1 deselected, 125 warnings in 266.39s (0:04:26)`**.
  - Warnings were PyJWT `InsecureKeyLengthWarning` (from the local 14-byte dev `SECRET_KEY` in `.env`, which `validate_runtime_settings()` explicitly blocks in `production`) and `qdrant_client` mocked-URL version-check warnings in `test_retriever.py`.

---

## E. Hosting, CORS, TLS & Storage Strategy

### 1. Hosting Comparison & Recommendation

| Component | Option A (Recommended) | Option B (Single VPS + Compose) | Trade-off |
|---|---|---|---|
| **Frontend** | **Vercel** (Next.js native) | Vercel / VPS | Automatic HTTPS, preview URLs, zero ops |
| **Backend API** | **Render / Railway Docker Web Service** (`>= 2 GB RAM` tier for `all-MiniLM-L6-v2` + PyTorch CPU) | Fly.io / EC2 / DigitalOcean Droplet (Docker Compose + Caddy/Nginx) | PaaS gives managed TLS, zero-downtime deploys, secret UI, pre-deploy migration hook (`alembic upgrade head`); VPS gives cheapest persistent disk (`backend_prod_uploads`) on 1 node |
| **PostgreSQL** | **Managed PostgreSQL** (Render Postgres / Neon / Supabase) | Postgres container on VPS | Managed automated daily backups, TLS, zero volume admin |
| **Vector DB** | **Qdrant Cloud** (Free/Starter cluster, HTTPS + `QDRANT_API_KEY`) | Qdrant container on VPS | Managed snapshots, TLS, API-key auth without managing Qdrant disk |
| **File Storage** | **Cloudflare R2 / AWS S3** (private bucket) | Persistent disk volume on single-node VPS/Render | Required before running >1 backend instance so uploads & background jobs share files |

**Recommendation:** Deploy Frontend on **Vercel**, Backend on **Render** (Docker service using root `Dockerfile`, `>= 2 GB RAM`, pre-deploy command `alembic upgrade head`), **Managed PostgreSQL**, and **Qdrant Cloud** (configured via `QDRANT_URL` + `QDRANT_API_KEY`). Start with single-instance backend + S3-compatible private bucket (R2/S3) once object-storage credentials are provisioned in Section H.

### 2. CORS, HTTPS & Storage Lifecycle Plan

- **CORS Configuration Progression:**
  - *Development:* `ENVIRONMENT=development`, `BACKEND_CORS_ORIGINS=["http://localhost:3000"]`.
  - *Local Prod Compose Testing:* keep HTTPS allowlist or, only if browser-testing against local HTTP Compose before domain setup, set explicit `ALLOW_INSECURE_CORS_LOCALHOST=true`.
  - *Public Production (Section H):* `ENVIRONMENT=production`, `ALLOW_INSECURE_CORS_LOCALHOST=false`, `BACKEND_CORS_ORIGINS=["https://<vercel-app-domain>"]`. Wildcards (`*`) and `http://` origins fail startup validation.
- **HTTPS / TLS Termination:** Rely on the hosting provider's managed TLS edge (Vercel + Render/Railway/Cloudflare), which forwards `X-Forwarded-Proto` and `X-Forwarded-For` to Uvicorn (`--proxy-headers`). Do not add an extra Nginx/Caddy container unless self-hosting on a raw VPS.
- **File Storage & Object Storage Strategy (E5):**
  - Current runtime writes UUID-named PDFs (`{source_id}.pdf`) to `UPLOAD_DIR` (`/app/uploads` backed by Docker volume `backend_prod_uploads` across container recreations) with quarantine-then-delete + Qdrant cleanup in `source_service.py` / `notebook_service.py`.
  - For horizontal cloud scaling in Section H, switch `UPLOAD_DIR` reads/writes to a private S3/R2 bucket (`Block Public Access` enabled, SSE-S3/AES-256 server-side encryption, IAM least-privilege per-bucket `GetObject`/`PutObject`/`DeleteObject`, short-lived presigned GET URLs if PDF download is added later, and object key prefix `{user_id}/{notebook_id}/{source_id}.pdf` deleted alongside PostgreSQL + Qdrant on source/notebook deletion). Intentionally omitted `boto3` here until provider credentials exist.

### 3. Backup & Recovery Plan (E8)

| Asset | Frequency & Retention | Recovery Sequence | Consistency & Verification |
|---|---|---|---|
| **PostgreSQL** | Managed daily automated snapshots + PITR (7–30 day retention) or `pg_dump` pre-migration | 1. Restore DB snapshot to isolated instance<br>2. Verify `alembic current`<br>3. Point `DATABASE_URL` | Authoritative source of truth for users, notebooks, sources, notes, conversations |
| **Qdrant Vectors** | Qdrant Cloud daily collection snapshots (7–30 days) or `POST /collections/{name}/snapshots` | 1. Restore Qdrant snapshot matching Postgres backup timestamp<br>2. For drift, re-index missing sources/notes | If Qdrant snapshot lags Postgres deletions, run reconciliation cleanup by checking orphaned `source_id`/`note_id` payloads against Postgres |
| **Uploaded PDFs** | Object storage versioning + 30-day noncurrent version expiry (or Docker volume `tar` backup on single-node VPS) | Restore `/app/uploads` or S3 bucket objects | Verify `source.file_path` files exist for all `COMPLETED` rows |
| **Env & Secrets** | Store in hosting provider secret manager + encrypted offline password manager | Re-provision env vars (`SECRET_KEY`, `DATABASE_URL`, `QDRANT_API_KEY`, `LLM_API_KEY`); never commit `.env*` | Rotating `SECRET_KEY` invalidates active JWTs cleanly |

---

## F. Remaining Deployment-Dependent Work (Section H)

1. Provision production Vercel, Render/Railway, Managed PostgreSQL, Qdrant Cloud, and private S3/R2 bucket with provider credentials.
2. Replace placeholder `BACKEND_CORS_ORIGINS` with the actual production Next.js frontend `https://` origin and set `TRUSTED_PROXIES` to the platform reverse-proxy IPs.
3. Implement thin S3/R2 storage adapter (`boto3`) when object storage credentials are available (if scaling beyond 1 backend instance or ephemeral PaaS disk).
4. Configure provider automated backups, spending/quota alerts on the LLM provider, and post-restore smoke verification.

---

## G. Known Limitations

- Rate limiting (`InMemoryRateLimiter`) and ingestion concurrency (`threading.BoundedSemaphore`) are process-local (`workers=1`); multi-replica scaling will require Redis/external worker queues later.
- Legacy root `requirements.txt` (from early prototyping) remains untouched outside Docker/backend runtime (`backend/requirements.txt` is the active runtime manifest).
- Local `rag_notebook_backend_prod` container verification runs against local `.env.prod` over `http://127.0.0.1:8000` (TLS is handled at edge upon public deployment).

---

## H. Final Verdict

**PASS** — Production deployment configuration, secret/isolation fail-closed checks, CORS & security headers, `/api/v1/health/ready`, one-shot migration orchestration, resource/log limits, 0-CVE runtime dependency remediation, Docker build/startup verification, and hosting/storage/backup plans are complete and verified for the intended backend pre-deployment scope (with provider-dependent cloud/S3 provisioning cleanly documented for Section H).

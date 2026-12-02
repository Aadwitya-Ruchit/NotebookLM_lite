# RAG Notebook Lite

Multi-tenant Retrieval-Augmented Generation (RAG) notebook backend built with FastAPI, PostgreSQL, Qdrant, LangChain, and local `sentence-transformers` embeddings.

## Problem Statement

General LLM chat interfaces mix unrelated documents, lack verifiable per-source citations, and cannot enforce strict multi-tenant boundaries across user workspaces. RAG Notebook Lite isolates every notebook's PDFs, user notes, and conversation history per authenticated user and grounds answers in retrieved notebook context with deterministic metadata and inline citation validation.

## Main Features

- **JWT Authentication & Account Isolation:** Registration, login, and active-user checks (`PyJWT` HS256, `bcrypt` password hashing via `passlib`).
- **Notebook Workspaces:** Per-user CRUD for notebooks with cascading cleanup of PostgreSQL records, local uploaded PDFs, and Qdrant vectors.
- **PDF Ingestion Pipeline:** Validated PDF upload (`<= 10 MB`, `.pdf`, `application/pdf`, `%PDF-` signature), background extraction (`pypdf`), chunking (`800` chars / `150` overlap), local embedding (`384`-dim), and Qdrant indexing with status tracking (`PENDING` → `PROCESSING` → `COMPLETED` / `FAILED`).
- **Indexed User Notes:** CRUD for notebook notes that are synchronously chunked, embedded, and indexed in Qdrant (`content_type="note"`), and cleaned up on update/delete.
- **Grounded Chat & Citations:** Tenant-scoped retrieval (`top_k=5`, `score_threshold=0.30`), token-budgeted context (`2500` tokens), bounded conversation history (`6` messages), runtime inline citation validation, and deterministic empty-retrieval fallback.
- **Observability & Security Hardening:** `X-Request-ID` correlation, structured JSON logs with secret redaction, admin-only `/api/v1/metrics`, sliding-window rate limiting, `1 MiB` JSON body cap, PDF resource bounds, and production Compose readiness.

## Technology Stack

| Layer | Technology |
|---|---|
| API Framework | FastAPI `0.142.0`, Uvicorn `0.54.0`, Pydantic `2.13.5` |
| Database & Migrations | PostgreSQL 16, SQLAlchemy `2.1.2`, `psycopg` `3.3.6`, Alembic `1.20.0` |
| Vector Store | Qdrant `v1.18.2` (`qdrant-client` `1.19.1`, cosine similarity) |
| RAG & Embeddings | `langchain-core` `1.6.12`, `langchain-text-splitters` `1.1.3`, `sentence-transformers/all-MiniLM-L6-v2` (384 dims), `pypdf` `7.2.0` |
| LLM Abstraction | OpenAI-compatible client (`openai` `3.40.0`, default base `https://api.aicredits.in/v1`) |
| Auth & Security | `PyJWT` `2.15.1` (HS256), `passlib` + `bcrypt` `4.0.1` |
| Containerization | Docker multi-stage image (`python:3.12-slim`), Docker Compose v5 |
| Planned Frontend (Section G) | Next.js, TypeScript, Tailwind CSS, shadcn/ui *(not yet built)* |

## Architecture Overview

The backend follows a layered FastAPI design (`API Routes → Services → Repositories / RAG Components → PostgreSQL & Qdrant`) wrapped by ASGI middleware for correlation IDs, JSON body limits, rate limiting, security headers, and CORS.

```mermaid
flowchart LR
    Client["Client / Planned Next.js UI"] --> MW["ASGI Middleware (Request ID, 1 MiB Body Limit, Rate Limit, Security Headers, CORS)"]
    MW --> Routes["FastAPI Routers (/api/v1)"]
    Routes --> Services["Service Layer (Auth, Notebook, Source, Ingestion, Note, Chat)"]
    Services --> Repos["SQLAlchemy Repositories"]
    Services --> RAG["RAG Pipeline (DocumentProcessor, Chunker, EmbeddingService, Retriever, ContextBuilder, CitationValidator)"]
    Repos --> PG["PostgreSQL 16"]
    RAG --> Qdrant["Qdrant Vector DB (384-dim Cosine)"]
    Services --> Disk["Local Volume / Uploads (S3/R2 Planned)"]
    RAG --> LLM["OpenAI-Compatible LLM Provider"]
```

## RAG Pipeline Flow

```mermaid
flowchart TD
    Q["User Question + notebook_id"] --> Auth["JWT Auth + Notebook Ownership Check"]
    Auth --> Embed["Embed Query (all-MiniLM-L6-v2, 384 dims)"]
    Embed --> Search["Qdrant Search (filter: user_id + notebook_id, top_k=5, threshold=0.30)"]
    Search -->|No chunks above threshold| Fallback["Deterministic Abstention Fallback + Persist Turn"]
    Search -->|Chunks found| Ctx["ContextBuilder (max 2500 tokens, sanitized headers)"]
    Ctx --> Hist["Load Last 6 Conversation Messages"]
    Hist --> Prompt["System Prompt + Untrusted Context Block + Question"]
    Prompt --> LLM["LLM Generation (temperature=0.2, max_tokens=1000)"]
    LLM --> Cit["Inline Citation Validation + Source Metadata Deduplication"]
    Cit --> Persist["Atomic DB Commit (user + assistant messages)"]
```

## Multi-Tenant Isolation

Every protected endpoint derives `user_id` exclusively from the verified JWT (`get_current_user`) and ignores client-supplied ownership fields:

- **PostgreSQL:** Repository lookups (`NotebookRepository`, `SourceRepository`, `NoteRepository`, `ConversationRepository`, `MessageRepository`) scope queries by `user_id` (and `notebook_id` where applicable), returning `404` on cross-user or cross-notebook mismatches.
- **Qdrant:** `VectorStore.upsert_chunks()` overwrites `user_id`, `notebook_id`, `source_id`/`note_id`, and `content_type` from trusted server arguments; `VectorStore.search()` fails closed if `user_id` or `notebook_id` is missing and enforces a mandatory `must` filter on both keys.
- **Disk Storage:** Uploaded PDFs are stored under UUID filenames (`{source_id}.pdf`), stripped of directory traversal components.

## Database & Vector Database Design

- **PostgreSQL Tables (6):** `users`, `notebooks`, `sources`, `notes`, `conversations`, `messages` (JSONB `citations` column, indexed foreign keys, ORM cascade delete-orphan). See [DATABASE_AND_QDRANT.md](docs/DATABASE_AND_QDRANT.md).
- **Qdrant Collection:** `rag_notebook_chunks` (dev) / `rag_notebook_prod_chunks` (prod), `384`-dim `COSINE` distance, keyword payload indexes on `user_id`, `notebook_id`, `source_id`, `note_id`, and `content_type`.

## Evaluation Methodology & Measured Results

Evaluated on an **18-question synthetic NebulaDB golden dataset** (`15` answerable, `3` unanswerable, `13` pre-chunked passages: `10` PDF + `3` note chunks). See [EVALUATION.md](docs/EVALUATION.md).

- **Retrieval (`K=3` and `K=5`, `RETRIEVAL_SCORE_THRESHOLD=0.30`):** Hit Rate `100.00%`, Recall `100.00%`, MRR `1.0000`, Precision `53.33%` (`K=3`) and `32.00%` (`K=5`).
- **Threshold Calibration:** `0.30` preserves `100%` recall (`61/75` answerable chunks kept); unanswerable queries still retrieve above `0.30` (`0/3` threshold abstained) because raising the cutoff to `0.55` degrades answerable recall to `66.67%`.
- **LLM-as-a-Judge (`aicredits` / `gpt-4o-mini`, 15/15 answerable queries):** Faithfulness `1.0000`, Answer Relevance `1.0000`, Context Precision `0.9867`, deterministic metadata citation checks `15/15` passed; offline runtime inline citation validation passed `14/15` (`1` malformed mixed marker flagged).

## Performance & Observability Summary

- **Observability:** End-to-end `X-Request-ID` propagation, structured JSON logging with secret redaction, and admin-restricted `GET /api/v1/metrics` tracking stage latencies (`chat_total`, `query_embedding`, `vector_retrieval`, `context_building`, `llm_generation`, `citation_validation`), token counters, empty-retrieval rates, and LLM error categories.
- **In-Process Benchmark (`mock_stub` LLM, 20 requests/scenario, rate limiting off):**
  - Concurrency `1`: `2.76 req/s`, client avg `361.78 ms` (`P95` `383.34 ms`), `0%` errors.
  - Concurrency `4`: `5.75 req/s`, client avg `681.53 ms` (`P95` `780.96 ms`), `0%` errors.
  - *Caveat:* Uses deterministic zero-latency stub LLM and in-process `TestClient`; external LLM latency dominates real-world chat latency. See [OBSERVABILITY_AND_PERFORMANCE.md](docs/OBSERVABILITY_AND_PERFORMANCE.md).

## Security Controls & Test Evidence

- **Implemented & Tested:** Fail-closed JWT (`PyJWT` HS256, `>= 32`-char `SECRET_KEY` in `production`, 30-min expiry), `bcrypt` hashing, active-user check, cross-user/cross-notebook PostgreSQL & Qdrant isolation, header-sanitized untrusted context delimiters, PDF limits (`200` pages, `2M` chars, `30s` timeout, `2` concurrent ingestions, `10 MB` upload cap), `1 MiB` JSON body cap, sliding-window rate limits, secret redaction in logs/500s, quarantine-then-delete cleanup, and 0 OSV PyPI vulnerabilities across 43 runtime packages.
- **Latest Complete Backend Test Run (Section E):** **`265 passed, 1 deselected, 125 warnings`** (`1` deselected opt-in `eval_judge` live LLM test via `pytest.ini`). See [SECURITY.md](docs/SECURITY.md).

## Local Development Setup

```powershell
# 1. Start local PostgreSQL 16 and Qdrant
docker compose up -d

# 2. Create/activate Python 3.12 virtual environment and install dependencies
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt -r backend\requirements-dev.txt

# 3. Configure backend\.env (see .env.prod.example for variable list), then migrate & run
cd backend
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

## Environment Configuration

Development loads `backend/.env`; production Compose loads `--env-file .env.prod` (modeled on [.env.prod.example](.env.prod.example)). Key variables:

- `ENVIRONMENT` (`development` | `production`), `DEBUG` (`false` in prod), `LOG_LEVEL` (`INFO`)
- `DATABASE_URL`, `TEST_DATABASE_URL`, `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `QDRANT_TIMEOUT`
- `SECRET_KEY` (`>= 32` random chars in `production`), `BACKEND_CORS_ORIGINS` (explicit HTTPS allowlist in `production`)
- `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT`, `LLM_MAX_TOKENS`
- `MAX_PDF_PAGES`, `MAX_EXTRACTED_TEXT_CHARS`, `PDF_PROCESSING_TIMEOUT_SECONDS`, `MAX_CONCURRENT_INGESTIONS`, `MAX_JSON_BODY_BYTES`, `RATE_LIMIT_ENABLED`, `TRUSTED_PROXIES`

## Docker Deployment (Local Production Stack)

```powershell
# Validate, build, run one-shot Alembic migration, and start healthy services
docker compose -f docker-compose.prod.yml --env-file .env.prod config --quiet
docker compose -f docker-compose.prod.yml --env-file .env.prod build backend
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --wait
```

This runs PostgreSQL 16 and Qdrant `v1.18.2` on an internal-only bridge network (`rag_prod_network`), runs `migrate` (`alembic upgrade head`) once before starting `backend` (`appuser` UID `10001`), and binds only `127.0.0.1:8000` with `/api/v1/health/ready`. See [DEPLOYMENT.md](docs/DEPLOYMENT.md) for cloud hosting plans.

## API Documentation

- Interactive Swagger UI (when running locally): `http://127.0.0.1:8000/docs`
- OpenAPI JSON schema: `http://127.0.0.1:8000/openapi.json`
- Full endpoint reference: [docs/API.md](docs/API.md)

## Known Limitations & Future Improvements

- **Process-Local State:** `InMemoryRateLimiter` and `threading.BoundedSemaphore` are single-process (`workers=1`); multi-replica scaling requires Redis and external background workers.
- **Local Disk Storage:** Uploaded PDFs are stored on a local Docker volume (`backend_prod_uploads`); multi-instance cloud scaling requires an S3/R2 object-storage adapter.
- **Public Deployment & Frontend Pending:** Frontend (Next.js) is not yet built (Section G), and public cloud deployment/TLS/CORS domain binding remain for Section H.
- **Evaluation Scope:** Golden dataset is 18 synthetic NebulaDB queries over pre-chunked passages rather than large-scale multi-domain binary PDFs.

## Project Status & Detailed Docs

- **Completed Backend Sections:** A (DB Migrations), B & B.1 (RAG Pipeline & Calibration), C (Observability & Performance), D (Security & Reliability), E (Local Production Deployment Readiness), F (Documentation).
- **Documentation Index:** [Architecture](docs/ARCHITECTURE.md) | [API Reference](docs/API.md) | [Database & Qdrant](docs/DATABASE_AND_QDRANT.md) | [Evaluation](docs/EVALUATION.md) | [Observability & Performance](docs/OBSERVABILITY_AND_PERFORMANCE.md) | [Security](docs/SECURITY.md) | [Deployment](docs/DEPLOYMENT.md)

# Changes — Day 16: Persistent Conversation Memory & Bounded History

## 1. Overview
Implemented Day 16 of the RAG Notebook project, introducing persistent conversation memory, bounded chat history (6 messages / 3 turns), source citation persistence, transaction-safe message storage, and conversation management endpoints.

---

## 2. Changes by Component

### A. Repositories (`backend/app/repo/`)
- **`conversation_repo.py`**:
  - Added support for deferred commit (`commit: bool = True`) to allow participation in atomic multi-step chat transactions.
  - Added `delete()` method for removing a conversation.
- **`message_repo.py`**:
  - Added message role validation (`validate_role`) enforcing allowed roles (`"user"`, `"assistant"`, `"system"`).
  - Added `create()` with content and role validation and optional deferred commit.
  - Updated `list_by_conversation()` to retrieve the latest N messages in chronological order (querying descending by `created_at` and `id` with a limit, then reversing) or all messages when no limit is provided.

### B. Schemas (`backend/app/schemas/`)
- **`chat.py`**:
  - Added optional `conversation_id: UUID | None = None` to both `ChatRequest` and `ChatResponse`.
- **`conversation.py`**:
  - Created schemas `ConversationCreate`, `ConversationResponse`, and `MessageResponse` to serialize conversations and messages with JSONB citation metadata.

### C. LLM Integration (`backend/app/llm/`)
- **`base.py` & `openai_compatible.py`**:
  - Added optional `history: list[dict[str, str]] | None = None` parameter to `BaseLLMProvider.generate()`.
  - In `OpenAICompatibleProvider`, history turns are injected between the system prompt and the current user prompt.
  - Retrieved notebook context remains strictly inside the user prompt, keeping conversation history and document context separated.

### D. Chat Service (`backend/app/services/chat_service.py`)
- Extended `ChatService.answer()` to accept `conversation_id`, `history`, and `db`.
- Validates that the provided `conversation_id` belongs to both the authenticated user and the requested notebook (returning 404 on mismatch).
- Automatically initializes a new conversation if `conversation_id` is omitted.
- Loads recent conversation history bounded to the latest 6 messages.
- Persists both user and assistant messages atomically in PostgreSQL upon completion.
- Persists fallback responses too when retrieval returns no chunks or empty context.
- Handles LLM errors safely: transactions roll back and no misleading assistant messages are saved on failure.

### E. API Routes (`backend/app/api/routes/` & `backend/app/api/v1/api.py`)
- **`chat.py`**:
  - Connected database session `db` and optional `conversation_id` to `ChatService.answer()`.
- **`conversations.py`**:
  - Added `GET /notebooks/{notebook_id}/conversations`: Lists conversations for a notebook, validating notebook ownership.
  - Added `POST /notebooks/{notebook_id}/conversations`: Explicit conversation creation endpoint.
  - Added `GET /conversations/{conversation_id}/messages`: Retrieves messages for a conversation in chronological order, validating user ownership.
  - Added `DELETE /conversations/{conversation_id}`: Deletes a conversation and cascades deletion to all associated messages.
- **`api.py`**:
  - Registered `conversations_router` with `api_router`.

### F. Testing & Configuration (`backend/tests/`)
- **`conftest.py`**:
  - Registered `Conversation` and `Message` models so tables are properly initialized in the test database.
- **`test_conversations.py`**:
  - Added 11 tests verifying conversation persistence, follow-up history, bounded 6-message window, citation persistence, fallback response persistence, cross-user and cross-notebook isolation, listing endpoints, cascade deletion, role validation, and transaction safety on LLM timeout.
- **`test_chat_service.py` & `test_llm_provider.py`**:
  - Added unit tests for history forwarding, 6-message truncation, context separation, and message array formatting.

---

## 3. Verification
- Ran the full test suite (`pytest` in `backend`): **115 passed in 186.98s**.

---

# Changes — Day 17 Step 1: Evaluation Infrastructure

## 1. Overview
Implemented the isolated evaluation test infrastructure for Day 17 RAG evaluation. It sets up dedicated evaluation fixtures with ephemeral Qdrant collections, deterministic database records, and stable logical fixture keys, ensuring zero mutation of production vector collections and test suites.

---

## 2. Changes by Component

### A. Test Configuration (`backend/pytest.ini`)
- Created `pytest.ini` registering the custom marker `eval_judge`.
- Configured `addopts = -m "not eval_judge"` so normal test runs execute all existing tests and fast deterministic evaluation tests, while excluding external live LLM judge calls.

### B. Evaluation Test Fixtures (`backend/tests/eval/conftest.py`)
- Created `eval_collection_name` generating unique ephemeral collection names (`eval_chunks_<uuid>`).
- Created `eval_vector_store` providing an isolated Qdrant vector store that creates the collection and deletes it during teardown.
- Created `eval_embedding_service` (session-scoped) and `eval_retriever` bound to the evaluation vector store.
- Created `eval_user` and `eval_notebook` with explicit teardown deletion.
- Created `EvalEnvironment` dataclass mapping stable logical keys (`note_ids`, `source_ids`) to actual UUIDs with indexing helpers.

### C. Infrastructure Smoke Tests (`backend/tests/eval/test_eval_infrastructure.py`)
- Added smoke tests verifying:
  - Evaluation Qdrant collection is completely isolated from production collection.
  - Evaluation `Retriever` uses the isolated evaluation `VectorStore`.
  - Chunks can be indexed and retrieved with proper metadata and tenant isolation.
  - Teardown properly deletes the evaluation collection from Qdrant.

---

## 3. Verification
- Evaluation smoke tests: **4 passed in 21.48s**.
- Full backend test suite: **119 passed in 135.85s**.

---

# Changes — Day 17 Step 2: Golden Evaluation Dataset

## 1. Overview
Created an original, self-contained evaluation corpus (NebulaDB architecture & operations documentation) with 18 benchmark questions, mapped ground-truth chunks, and runtime ID resolution for deterministic RAG retrieval evaluation.

---

## 2. Changes by Component

### A. Evaluation Corpus (`backend/tests/eval/corpus.py`)
- Created `CORPUS_SOURCES` containing two multi-page PDF document specifications (`nebuladb_architecture.pdf` with 3 pages and 6 chunks, `nebuladb_operations.pdf` with 2 pages and 4 chunks).
- Created `CORPUS_NOTES` containing three technical notes (`note_cluster_deployment`, `note_compaction_tuning`, `note_user_access_policy`) with deliberate content overlap with the PDF documents.
- Created `populate_eval_corpus` helper function to index all evaluation sources and notes into the isolated evaluation environment.

### B. Golden Evaluation Dataset (`backend/tests/eval/eval_dataset.json`)
- Created 18 benchmark evaluation questions with stable logical keys (`source_key`, `note_key`, `page`, `chunk_index`):
  - 3 direct factual questions.
  - 2 questions requiring multiple chunks.
  - 2 questions requiring multiple PDF pages.
  - 3 note-only questions.
  - 3 mixed PDF and note questions.
  - 2 questions with multiple relevant chunks.
  - 3 unanswerable questions.
- Excluded dynamic database UUIDs from the JSON file to keep ground-truth definitions stable and reproducible.

### C. Fixture Resolution (`backend/tests/eval/conftest.py`)
- Added `load_eval_dataset()` to parse the evaluation dataset JSON.
- Added `map_dataset_to_fixture_ids()` to resolve logical source/note keys to actual runtime database UUIDs in `EvalEnvironment`.
- Added `eval_corpus_env` fixture to provide a pre-populated evaluation environment.

### D. Dataset Validation Tests (`backend/tests/eval/test_eval_dataset.py`)
- Added 5 validation tests verifying:
  - Question count (18 questions) and ID uniqueness.
  - Mandatory fields and type enforcement.
  - Category coverage across all 7 categories and at least 3 unanswerable questions.
  - Valid corpus reference for every expected chunk.
  - Runtime resolution of logical keys to actual database UUIDs.

---

## 3. Verification
- Dataset validation & infrastructure tests: **9 passed in 13.27s**.

---

# Changes — Day 17 Step 3: Deterministic Retrieval Evaluation

## 1. Overview
Implemented deterministic retrieval evaluation calculating Hit Rate@K, Recall@K, Precision@K, and MRR@K for K=3 and K=5 using stable metadata matching against the golden evaluation corpus. Added standalone CLI execution and dedicated unit and integration tests.

---

## 2. Changes by Component

### A. Retrieval Evaluation Script (`backend/tests/eval/evaluate_retrieval.py`)
- Created `get_chunk_identity` and `get_expected_chunk_identity` extracting deterministic composite tuples: `("source", source_id, page, chunk_index)` and `("note", note_id, chunk_index)`.
- Created `evaluate_question_retrieval` to compute Hit, Recall, Precision, and Reciprocal Rank at cutoff K.
- Created `aggregate_retrieval_metrics` calculating dataset-wide Hit Rate@K, Recall@K, Precision@K, and MRR@K.
- Created `evaluate_retrieval` running all answerable questions through the existing `Retriever` and separately tracking unanswerable question behaviors.
- Created `format_retrieval_report` producing a structured terminal summary table.
- Added standalone CLI support in `main()` with isolated ephemeral test resources.

### B. Retrieval Metric Tests (`backend/tests/eval/test_retrieval_metrics.py`)
- Added 10 tests covering:
  - Source and note composite identity extraction.
  - Full retrieval success, zero matches, rank 1, rank 3, partial recall, and fewer than K results.
  - Proper exclusion of unanswerable questions from ranking metrics.
  - Full end-to-end evaluation run against the golden dataset.

---

## 3. Verification
- Retrieval metric & evaluation tests: **10 passed in 10.59s**.
- Total evaluation test suite: **19 passed in 17.99s**.
- CLI benchmark executed successfully producing the retrieval evaluation report.

---

# Changes — Day 17 Step 4: Deterministic Citation and Abstention Evaluation

## 1. Overview
Implemented deterministic citation metadata validation and no-context abstention tests for `ChatService`, verifying citation grounding against retrieved chunks and fallback behavior without calling external LLM APIs.

---

## 2. Changes by Component

### A. Citation Validator (`backend/tests/eval/citation_validator.py`)
- Added `validate_citations()` and `normalize_citation()` reusing `app.schemas.chat.SourceReference`.
- Verifies that every citation has a valid type (`"source"` or `"note"`), required identifiers (`source_id` + `page` for PDFs; `note_id` for notes), matches retrieved chunk metadata, and detects duplicate citations consistently (`allow_duplicates=False` by default).
- Explicitly documents that inline citation markers in LLM text are not parsed by `ChatService` (`INLINE_CITATION_VALIDATION_SUPPORTED = False`).

### B. Citation Validation Tests (`backend/tests/eval/test_citation_validation.py`)
- Added 9 deterministic tests covering valid PDF/note citations, wrong `source_id`, wrong `page`, invalid `note_id`, citations against empty retrieval, missing identifiers, duplicate handling, and `ChatService.answer()` citation output.

### C. Abstention & Fallback Tests (`backend/tests/eval/test_abstention.py`)
- Added 4 deterministic tests covering:
  - No retrieved chunks -> returns fallback message with empty `sources` and skips LLM call.
  - Empty context (whitespace chunks) -> returns fallback message with empty `sources` and skips LLM call.
  - Real `Retriever` on empty notebook -> returns empty chunks and triggers fallback without LLM call.
  - Unanswerable question with non-empty irrelevant chunks -> verifies existing `ChatService` delegates abstention to the LLM prompt while returned metadata citations remain grounded in retrieved chunks.

---

## 3. Verification
- Evaluation test suite (`pytest tests/eval/ -v`): **32 passed in 27.94s** (4 abstention + 9 citation + 19 existing eval tests).

---

# Changes — Day 17 Step 5: Opt-in LLM-as-a-Judge & Combined Evaluation Summary

## 1. Overview
Implemented an opt-in LLM-as-a-judge module evaluating Faithfulness, Answer Relevance, and Context Precision, along with strict JSON validation, JSON export, and a combined Day 17 summary separating deterministic metrics from LLM-judge scores.

---

## 2. Changes by Component

### A. LLM Judge & Combined Summary (`backend/tests/eval/evaluate_groundedness.py`)
- Added separate judge prompts for **Faithfulness**, **Answer Relevance**, and **Context Precision** (isolated from application `ChatService` prompts).
- Added `parse_judge_response()` and `JudgeEvaluationError` to enforce structured JSON with `score` in `[0.0, 1.0]` and non-empty `explanation`, rejecting booleans, out-of-range scores, missing fields, and malformed JSON.
- Added `evaluate_groundedness()` reusing `app.llm.factory.get_llm_provider()`, disabled by default unless `run_judge=True` is explicitly provided.
- Recorded full evaluation metadata (`question_id`, `question`, `answer`, `context`, scores, explanations, `provider`, `model`, `evaluated_at`) and added `export_eval_results()` for JSON export.
- Added `build_combined_evaluation_summary()` and CLI (`--run-judge`, `--output`) clearly distinguishing deterministic metrics from opt-in judge metrics.

### B. Judge Unit & Opt-in Tests (`backend/tests/eval/test_groundedness_judge.py`)
- Added 19 mocked deterministic unit tests verifying JSON parsing, out-of-range scores, missing fields, malformed JSON, provider failures, default opt-in guardrails, JSON export, and combined summary formatting.
- Added 1 opt-in live test marked `@pytest.mark.eval_judge` (excluded from normal `pytest` runs by `backend/pytest.ini`).

---

# Changes — Day 18: Request Correlation, Structured Logging, Rate Limiting, Operational Metrics & Pentest Verification

## 1. Overview
Completed Day 18 deliverables for RAG Notebook Lite:
1. **Request Correlation & Propagation**: ContextVar-based request ID tracking, strict ASCII/length validation, logging Filter injection (`-` fallback), Starlette pure ASGI middleware, global exception handler header and body propagation, and background task context preservation.
2. **Structured RAG Pipeline Logging**: Machine-readable JSON logs for Retriever (separate embedding and vector search latencies, chunk metadata), ContextBuilder (character count, estimated tokens, token budget), and LLM generation (latencies, token usage, timeout/rate-limit error handling), with LogRecord attribute protection and secret leak sanitization.
3. **In-Memory Rate Limiting**: Bounded sliding-window rate limiter protecting registration, login, uploads, and chat endpoints. Implemented trusted-proxy IP parsing for unauthenticated requests and authenticated `user_id` isolation to prevent NAT cross-blocking. Returns 429 with `Retry-After` header and safe JSON payload.
4. **Operational Metrics Collector**: Thread-safe, bounded (1000-sample) latency reservoirs computing average and P95 latencies for chat, embedding, search, context construction, and LLM generation. Computes RAG quality indicators (empty retrieval rate, empty context rate, LLM failure rate, chunk counts, context token estimates), token usage counters, and marks runtime citation validation as unavailable (offline eval only). Exposed via protected `GET /api/v1/metrics`.
5. **Security & Pentest Verification**: Comprehensive security test suite verifying authentication, identity spoofing protection, cross-tenant notebook/source/note/conversation isolation, file upload path traversal neutralization, 10MB size limits, magic bytes validation, vector store tenant isolation, prompt injection resilience, and information disclosure prevention.

---

## 2. Changes by Component

### A. Core Architecture (`backend/app/core/`)
- **`correlation.py`**:
  - Implemented `request_id_var` ContextVar and `get_request_id()`.
  - Added `validate_request_id()` rejecting non-ASCII characters or IDs exceeding 128 characters.
  - Added `RequestIdFilter` injecting `request_id` and `endpoint` into log records.
  - Added pure ASGI `CorrelationIdMiddleware` setting context and injecting `X-Request-ID` into all response headers.
- **`logger.py`**:
  - Upgraded `JSONFormatter` to emit structured JSON with timestamp, level, event, request_id, notebook_id, duration_ms, and safe nested metadata.
  - Implemented reserved field protection and LogRecord attribute collision prevention in `log_event()`.
- **`rate_limit.py`**:
  - Implemented `parse_rate_limit()` supporting formats like `5/minute`, `10/second`, `100/hour`.
  - Implemented `extract_client_ip()` validating against `settings.TRUSTED_PROXIES` and extracting untrusted client IP.
  - Implemented `InMemoryRateLimiter` with thread-safe sliding window and automatic key eviction.
  - Added `RateLimitMiddleware` enforcing limits on register (`5/min`), login (`10/min`), uploads (`10/min`), and chat (`20/min`).
- **`metrics.py`**:
  - Created `MetricsCollector` with bounded `deque(maxlen=1000)` reservoirs for chat, embedding, search, context, and LLM latencies.
  - Implemented aggregate statistics (count, avg_ms, min_ms, max_ms, p95_ms).
  - Tracked operational indicators: empty retrieval rate, empty context rate, chat failure rate, LLM failure rate, chunk averages, and estimated context tokens.
  - Documented runtime citation validation as unavailable (`status: "unavailable"`).
- **`config.py`**:
  - Added rate limiting settings: `RATE_LIMIT_ENABLED`, `RATE_LIMIT_DEFAULT`, `RATE_LIMIT_AUTH_REGISTER`, `RATE_LIMIT_AUTH_LOGIN`, `RATE_LIMIT_UPLOADS`, `RATE_LIMIT_CHAT`, and `TRUSTED_PROXIES`.

### B. RAG Pipeline Instrumentation (`backend/app/rag/`, `backend/app/llm/`, `backend/app/services/`)
- **`retriever.py`**:
  - Instrumented separate embedding and vector search events with millisecond duration tracking.
  - Wired `metrics_collector.record_embedding()` and `metrics_collector.record_vector_search()`.
- **`context_builder.py`**:
  - Added context construction duration and estimated token counting.
  - Wired `metrics_collector.record_context_construction()`.
- **`openai_compatible.py`**:
  - Added structured logging and metrics recording for LLM generation duration, token usage, and failures.
  - Wired `metrics_collector.record_llm_generation()`.
- **`chat_service.py`**:
  - Added end-to-end chat request lifecycle logging and failure handling.
  - Wired `metrics_collector.record_chat()` on success, empty retrieval fallback, empty context fallback, and exceptions.
- **`ingestion_task.py`**:
  - Updated background ingestion task to use nested try/finally ensuring `request_id_var.reset()` runs reliably even on session or DB closure exceptions.

### C. API Routes (`backend/app/api/` & `backend/app/main.py`)
- **`main.py`**:
  - Registered `RateLimitMiddleware` inside `CorrelationIdMiddleware` so 429 responses retain `X-Request-ID`.
  - Exposed `Retry-After` and `X-Request-ID` in CORS configuration.
- **`metrics.py` (Route)**:
  - Created `GET /api/v1/metrics` returning operational summary, protected by `get_current_user`.
- **`api.py`**:
  - Registered `metrics_router` in `api_router`.

### D. Testing & Verification (`backend/tests/`)
- **`conftest.py`**:
  - Added `default_rate_limiter.reset()` in `clean_database` fixture to guarantee rate-limit isolation across test runs.
- **`test_correlation.py`**:
  - 15 tests verifying ID generation, preservation, invalid replacement, 4xx/500 header injection, background task cleanup, and concurrency.
- **`test_rag_logging.py`**:
  - 14 tests verifying JSON formatting, stage events, failure events, reserved field protection, and LogRecord attribute collision handling.
- **`test_rate_limit.py`**:
  - 7 tests verifying limit parsing, proxy trust extraction, deterministic sliding window, memory bounding, 429 threshold blocking, authenticated user isolation on shared IP, and disable toggle.
- **`test_metrics.py`**:
  - 9 tests verifying empty state, percentile math, quality rates, vector/context metrics, LLM token counters, bounded reservoirs, thread safety, and authenticated endpoint access.
- **`test_security_pentest.py`**:
  - 15 tests verifying auth rejection, invalid token handling, client user_id spoofing prevention, cross-tenant notebook/source/note/conversation isolation, upload path traversal neutralization, 10MB size limits, magic bytes validation, vector tenant isolation, prompt injection resilience, and information disclosure prevention.

---

## 3. Verification Summary
- **Target Test Suites**:
  - `tests/test_correlation.py`: **15 passed**
  - `tests/test_rag_logging.py`: **14 passed**
  - `tests/test_rate_limit.py`: **7 passed**
  - `tests/test_metrics.py`: **12 passed** (includes bounded search reservoir accuracy & admin authorization checks)
  - `tests/test_security_pentest.py`: **15 passed** (all pentest & tenant isolation tests verified)
  - `tests/test_embedding_service.py`: **4 passed** (includes process-wide singleton lifecycle test)
  - `tests/test_retriever.py`: **8 passed** (includes configured QDRANT_URL test)
- **Full Backend Test Suite**:
  - `pytest -v`: **236 passed, 1 deselected in 220.87s (3m 40s)**
  - Baseline was 198 passed, 1 deselected (+38 passing tests verified, 0 failures, 0 regressions).
  - Test isolation verified: ephemeral Qdrant test collections and isolated temporary upload directories prevent data pollution.

---

# Changes — Day 19: Test Isolation Fix, Production Multi-Stage Dockerfile & Hardened Docker Compose

## 1. Overview
Completed Day 19 deliverables for RAG Notebook Lite:
1. **Diagnosis & Regression Fix for Blocked Tests**:
   - Diagnosed test failures in `test_empty_retrieval_and_empty_context_fallbacks_logged` and `test_chat_lifecycle_failure_during_context_building`.
   - Identified root cause: `ChatService.__init__` fell back to `get_llm_provider()` which validates `settings.LLM_API_KEY` (empty in test environment).
   - Applied minimal, correct dependency injection: injected `llm_provider=Mock()` into the three `ChatService` test instances in `test_rag_logging.py`, matching the architecture pattern used across the test suite without weakening production config validation.
   - Hardened `MessageRepository.list_by_conversation` tie-breaking when two messages share the same millisecond timestamp, ensuring user messages sort before assistant replies deterministically.
2. **Production Multi-Stage Dockerfile**:
   - Created multi-stage `Dockerfile` (`python:3.12-slim` builder and runtime).
   - Configured non-root execution (`appuser`, UID/GID 10001).
   - Installed dependencies in builder stage virtualenv (`/opt/venv`).
   - Configured Python environment (`PYTHONUNBUFFERED=1`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH=/app`).
   - Created comprehensive root and backend `.dockerignore` files excluding `.env`, `.git`, tests, virtualenvs, and caches.
   - Built and verified image `rag-notebook-backend:test` (and tagged `rag-notebook-backend:prod`).
3. **Hardened Production Docker Compose (`docker-compose.prod.yml`)**:
   - Created dedicated production compose configuration preserving existing development `docker-compose.yml`.
   - Included FastAPI backend, PostgreSQL 16, and Qdrant.
   - Internal service-to-service Docker networking (`rag_prod_network`). No public exposure of PostgreSQL or Qdrant ports.
   - Named persistent volumes (`postgres_prod_data`, `qdrant_prod_data`, `backend_prod_uploads`).
   - Healthchecks on all services: PostgreSQL (`pg_isready`), Qdrant (TCP check via `/dev/tcp`), Backend (`curl /api/v1/health`).
   - Service dependency chaining: backend waits for healthy PostgreSQL and Qdrant before executing migrations and starting uvicorn.
   - Automated startup migration execution via `alembic upgrade head` before `uvicorn app.main:app` (never `Base.metadata.create_all()`).
   - No hardcoded production secrets: mandatory environment variables enforced via Compose interpolation (`${SECRET_KEY:?...}`, `${POSTGRES_PASSWORD:?...}`).
   - Created `.env.prod.example` template and updated `.gitignore` to allow tracking.

---

## 2. Changes by Component

### A. Testing & Fixes (`backend/tests/` & `backend/app/repo/`)
- **`backend/tests/test_rag_logging.py`**:
  - Injected `llm_provider=Mock()` in `test_empty_retrieval_and_empty_context_fallbacks_logged` (fallback 1 and fallback 2) and `test_chat_lifecycle_failure_during_context_building`.
- **`backend/app/repo/message_repo.py`**:
  - Added deterministic secondary ordering by role (`case((Message.role == 'user', 0), else_=1).asc()`) in `list_by_conversation` to prevent UUID random tie-breaker race conditions when user and assistant messages share identical transaction timestamps.

### B. Containerization & Production Deployment (`/` & `backend/`)
- **`Dockerfile` & `backend/Dockerfile`**:
  - Multi-stage build (`builder` with virtualenv, `runner` with minimal runtime and `curl`).
  - Non-root user `appuser` (UID 10001) owning `/app/uploads`.
  - Exposes port 8000; runs `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- **`.dockerignore` & `backend/.dockerignore`**:
  - Excludes `.env*`, `.git`, `tests/`, `__pycache__`, `venv`, and documentation.
- **`docker-compose.prod.yml`**:
  - Defined `postgres`, `qdrant`, and `backend` services.
  - Native healthchecks, restart policies, isolated internal network `rag_prod_network`, and persistent volumes.
  - Chained dependencies (`condition: service_healthy`).
  - Automated migration execution: `sh -c "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"`.
- **`.env.prod.example`**:
  - Added production environment configuration template.
- **`.gitignore`**:
  - Allowed tracking `!.env.prod.example`.

---

## 3. Verification Summary
- **Test Suite Verification**:
  - `python -m pytest backend/tests/test_rag_logging.py -q`: **17 passed, 1 warning**
  - `python -m pytest backend/tests -q`: **236 passed, 1 deselected, 3 warnings** (0 failures, 100% pass)
  - `python -m pip check`: **No broken requirements found.**
- **Docker Production Verification**:
  - Docker build: `docker build -t rag-notebook-backend:test .` completed successfully (exit code 0).
  - Production Compose boot: `docker compose -f docker-compose.prod.yml up -d` started all 3 containers and achieved `healthy` status on all 3.
  - Alembic migrations: automatically applied all 4 migrations (`fbd5241fddcd` -> `42629b50f6d4` -> `3d839de08adf` -> `8b2099a52ce8`).
  - Health endpoint: `http://localhost:8001/api/v1/health` responded with `{"status": "ok"}` (HTTP 200).
  - Security check: container runs as `appuser` (`uid=10001`, `gid=10001`).
  - Database connectivity: verified querying tables (`alembic_version`, `sources`, `notebooks`, `users`, `notes`, `conversations`, `messages`).
  - Qdrant connectivity: verified querying collection list over internal Docker DNS (`http://qdrant:6333`).
  - Development Compose compatibility: verified `docker compose up -d` boots development `rag_notebook_postgres` and `rag_notebook_qdrant` on standard ports without conflict.




---

# Changes — Section G: Frontend Architecture Blueprint

## 1. Overview
Prepared the complete Section G frontend architecture plan in `docs/FRONTEND_BLUEPRINT.md` after inspecting the backend FastAPI routes, Pydantic schemas, security/CORS configuration, and the existing Next.js 16.3.7 starter scaffold in `frontend/`. No application code, dependencies, or existing frontend files were modified.

## 2. Deliverables
- **`docs/FRONTEND_BLUEPRINT.md`**:
  - Defined the 5-route App Router structure (`/`, `/login`, `/register`, `/dashboard`, `/notebooks/[notebookId]`).
  - Planned the unified Notebook Workspace integrating Sources (with 3s status polling), Notes, Conversation History, and Grounded AI Chat + Citations.
  - Mapped every frontend action to verified FastAPI `/api/v1` endpoints and Pydantic schemas, and documented backend/doc discrepancies (missing `/auth/logout`, no token refresh, nested `/notebooks/{notebook_id}/sources/{source_id}` delete route, no conversation rename `PATCH`, no single-source `GET`, non-streaming chat).
  - Defined auth/session lifecycle, state management, security boundaries, and a 6-phase implementation roadmap.

### Revision — Blueprint Review Corrections
- Updated `docs/FRONTEND_BLUEPRINT.md` with the following corrections (planning/documentation only):
  - **Auth vs. Authz (`401` vs `403`) & Draft Preservation:** Only clear the session on `401` or `403` with `detail === "Inactive user"`; keep the session active on other `403` permission errors. Preserve unsaved note/chat drafts in `sessionStorage` on session expiry (cleared on explicit Logout) and documented `localStorage` JWT trade-offs.
  - **Unified Citations:** Verified `ChatResponse.sources` (`list[SourceReference]`) and `MessageResponse.citations` (`list[dict[str, Any]]`) against `chat_service.py` and specified a shared `normalizeCitations()` helper and `<CitationList />` component.
  - **Robust PDF Polling (`useSourcePolling`):** Replaced naive interval polling with sequential `setTimeout` + `AbortController`, `document.visibilityState` pause/resume, unmount/navigation cleanup, and a 3-consecutive-failure cap with manual Retry.
  - **Note Indexing Failure (`503`):** Documented `NoteService` rollback behavior—never optimistically save/index notes before `201`/`200`; keep the editor and unsaved draft intact on failure.
  - **Tab-Switching & Layer Separation:** Lifted draft state to `hooks/use-notebook-workspace.ts` (+ `sessionStorage` mirror) and separated `lib/api/*.ts`, `hooks/*.ts`, and `components/**/*.tsx` using only React hooks/Context.

---

# Changes — Section G, Phase 1: Foundation, Tooling & Authentication

## 1. Overview
Implemented Phase 1 of the frontend (`frontend/`) strictly following `docs/FRONTEND_BLUEPRINT.md`, without modifying backend code or starting Phase 2.

## 2. Files Added & Modified
- **Tooling & Config:**
  - `frontend/components.json`, `frontend/lib/utils.ts`, `frontend/app/globals.css`, `frontend/package.json` (initialized `shadcn/ui` and added `button`, `input`, `label`, `card` primitives).
  - `frontend/.env.local`, `frontend/.env.example` (`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`).
- **Types, API Client & Draft/Auth Layer:**
  - `frontend/types/api.ts`: TypeScript interfaces matching FastAPI Pydantic schemas.
  - `frontend/lib/api/client.ts`: Typed `fetch` wrapper (`apiRequest`, `ApiError`, `X-Request-ID` & `Retry-After` parsing, `401` / `403` `"Inactive user"` session-expiry handling vs. other `403` authorization errors).
  - `frontend/lib/api/auth.ts`: `registerUser`, `loginUser`, `fetchCurrentUser`.
  - `frontend/lib/auth/draft-storage.ts`: `sessionStorage` draft persistence across expiry/tab switches, cleared on explicit logout.
  - `frontend/lib/auth/auth-context.tsx`: `AuthProvider` and `useAuth` hook (`loading` / `authenticated` / `unauthenticated`, `/auth/me` hydration, login, register, logout).
  - `frontend/lib/validators.ts`: Email validation and safe relative `redirect` path check.
- **Components & App Router Pages:**
  - `frontend/components/ui/{button,input,label,card}.tsx`
  - `frontend/components/auth/auth-form.tsx`: Shared login/register form with client validation and error/status banners.
  - `frontend/components/layout/app-header.tsx`: Shared header with user email and Logout action.
  - `frontend/app/layout.tsx`: Wrapped root layout with `AuthProvider`.
  - `frontend/app/page.tsx`: Root entry redirect (`/` → `/dashboard` or `/login`).
  - `frontend/app/(auth)/layout.tsx`, `frontend/app/(auth)/login/page.tsx`, `frontend/app/(auth)/register/page.tsx`.
  - `frontend/app/(protected)/layout.tsx`: `AuthGuard` protecting routes and redirecting unauthenticated/expired users to `/login?redirect=...`.
  - `frontend/app/(protected)/dashboard/page.tsx`: Phase 1 placeholder confirming authenticated user identity.

## 3. Verification
- `npm run lint` (`frontend/`): **Passed** (0 errors).
- `npx tsc --noEmit` (`frontend/`): **Passed** (0 errors).
- `npm run build` (`frontend/`): **Passed** (`next build` succeeded, static routes `/`, `/_not-found`, `/dashboard`, `/login`, `/register`).
- Backend Auth Contract (`http://localhost:8000/api/v1/auth/{register,login,me}`): **Passed** via direct HTTP requests.
- Browser UI E2E (`http://localhost:3000`):
  - `/` → `/login`, `/login` → `/register`, and unauthenticated `/dashboard` → `/login?redirect=%2Fdashboard`: **Passed**.
  - Live browser form submission to `http://localhost:8000` was **blocked by CORS** because the currently running `rag_notebook_backend_prod` container on port `8000` uses `.env.prod` (`BACKEND_CORS_ORIGINS=["https://your-frontend-domain.com"]`) rather than `http://localhost:3000`.

### Phase 1 Development Backend & Browser E2E Verification
- Stopped `rag_notebook_backend_prod` (`docker stop rag_notebook_backend_prod`) without modifying `.env.prod`, `docker-compose.prod.yml`, or prod databases, and started the development backend (`uvicorn app.main:app --host 127.0.0.1 --port 8000` with `backend/.env` allowing `http://localhost:3000`).
- Verified `GET /api/v1/health` (`200 OK`) and `OPTIONS /api/v1/auth/login` (`200 OK`, `Access-Control-Allow-Origin: http://localhost:3000`).
- **Browser E2E Results (`http://localhost:3000` against dev backend):**
  - Unauthenticated `/` → `/login` redirect: **PASS**
  - Unauthenticated `/dashboard` → `/login?redirect=%2Fdashboard` redirect: **PASS**
  - Registration (`phase1_dev_e2e_20261203@example.com` → `/login?registered=1`): **PASS**
  - Invalid credentials (`HTTP 401` → `"Invalid email or password."`): **PASS**
  - Login & authenticated `/dashboard` access (`Signed in as phase1_dev_e2e_20261203@example.com`): **PASS**
  - Session persistence after `/dashboard` page reload: **PASS**
  - Logout UI flow (clicked `Log out` → redirected to `/login?redirect=%2Fdashboard`) & post-logout `/dashboard` redirect: **PASS**
  - Invalid/expired token tamper test & direct `localStorage`/`sessionStorage` draft-preservation inspection: **BLOCKED** in `webview_browser` (sandbox disables `page.evaluate` / direct storage access, and `/dashboard` has no Phase 1 UI to set/inspect drafts).
- Re-ran `npm run lint`, `npx tsc --noEmit`, and `npm run build` in `frontend/`: **All Passed** (exit code `0`).

### Phase 1Fixes — Transient Hydration Handling & Explicit Logout Navigation
- **Fixes Applied:**
  - `frontend/lib/auth/auth-context.tsx`: Added `"error"` to `AuthStatus` plus `authCheckError`, `retryAuthCheck()`, and `isExplicitLogout()` (via `explicitLogoutRef`, reset when arriving at `/login` or calling `login()`). In `hydrateSession()`, only `401` and `403` (`"Inactive user"`) clear the token and mark `unauthenticated`; other `403`s, `5xx`, and network errors preserve the token and transition to `status = "error"` with a recoverable retry message.
  - `frontend/components/auth/auth-error-fallback.tsx`: Shared recoverable error UI (`Retry` and `Log out` buttons) used by `frontend/app/(protected)/layout.tsx` and `frontend/app/page.tsx` when `status === "error"` (never granting protected-route access until `/auth/me` succeeds).
  - `frontend/app/(protected)/layout.tsx`: Skips `?redirect=` navigation when `isExplicitLogout()` is true so `logout()` navigates cleanly to `/login`.
- **Verification Results:**
  - `npm run lint`, `npx tsc --noEmit`, `npm run build` (`frontend/`): **All Passed** (exit code `0`).
  - `node --experimental-strip-types` unit check against `frontend/lib/api/client.ts`: **Passed** (`401` and `403` `"Inactive user"` clear token + trigger `authExpiredHandler`; other `403`, `500`, and network `TypeError` preserve token and do not trigger `authExpiredHandler`).
  - **Browser E2E (`http://localhost:3000` + dev FastAPI on `127.0.0.1:8000`):**
    - Login → `/dashboard` → reload (session hydration): **PASS**.
    - Explicit `Log out` → exact URL `http://localhost:3000/login` (no `?redirect=`): **PASS**.
    - Unauthenticated `/dashboard` → `http://localhost:3000/login?redirect=%2Fdashboard`: **PASS**.
    - Transient backend outage on `/dashboard` reload → stayed on `/dashboard`, hid protected content, displayed `"Unable to reach the server to verify your session. Please retry."` + `Retry` / `Log out`; restarting backend and clicking `Retry` re-validated `/api/v1/auth/me` (`200`) and restored `/dashboard` using the preserved token: **PASS**.

---

# Changes — Section G, Phase 2: Design System Alignment & Notebook Dashboard CRUD

## 1. Design System Alignment (`DESIGN.MD`)
- Aligned `frontend/app/globals.css`, `frontend/app/layout.tsx`, `frontend/components/ui/{button,card,input,textarea,dialog}.tsx`, `frontend/components/layout/app-header.tsx`, `frontend/components/auth/auth-form.tsx`, and `frontend/app/(protected)/layout.tsx` with `DESIGN.MD` (read-only source of truth):
  - **Typography:** `Google Sans` & `Google Sans Text` (weights 400 and 500 only).
  - **Palette:** `#FFFFFF` canvas, `#F3F7FB` surface, `#E9EDF1` surface-raised, `#1F1F1F` primary, `#000000` ink, `#3C4043` muted, `#45474D` faint, `#3186FF` hairline, `#0000EE` link, `#185AB8` primary hover, `#B1B0B0` disabled button.
  - **Geometry & Elevation:** Pill primary buttons (`rounded-full`), `24px` radius cards/dialogs/outline buttons, `0_4px_8px_0_rgba(0,0,0,0.05)` card elevation, `8px`-multiple spacing, and `>= 44px` interactive heights.

## 2. Phase 2 Files Added & Modified
- `frontend/lib/api/notebooks.ts`: Pure HTTP functions `listNotebooks`, `createNotebook`, `updateNotebook`, `deleteNotebook` matching `backend/app/api/routes/notebooks.py`.
- `frontend/components/ui/{dialog,textarea}.tsx`: Added via `shadcn` (zero new npm dependencies).
- `frontend/components/shared/confirm-delete-dialog.tsx`: Reusable destructive confirmation dialog.
- `frontend/components/dashboard/notebook-form-dialog.tsx`: Create / rename-edit notebook dialog with `title` (`1..255`) and `description` (`<= 5000`) validation.
- `frontend/components/dashboard/notebook-card.tsx`: Notebook card with title, description, updated date, Open link (`/notebooks/[notebookId]`), Rename, and Delete actions.
- `frontend/app/(protected)/dashboard/page.tsx`: Full Dashboard with loading skeletons, empty state, error + Retry state, success banners, responsive 1/2/4-column grid, and Notebook CRUD modals.
- `frontend/app/(protected)/notebooks/[notebookId]/page.tsx`: Minimal Phase 2 route target for opening a notebook (Phase 3–5 workspace features deferred).

## 3. Verification
- `npm run lint` (`frontend/`): **Passed** (0 errors, 0 warnings).
- `npx tsc --noEmit` (`frontend/`): **Passed** (0 errors).
- `npm run build` (`frontend/`): **Passed** (routes `/`, `/_not-found`, `/dashboard`, `/login`, `/register`, `/notebooks/[notebookId]`).

### Phase 2 Final Browser Verification & Dialog Fix
- **Fix Applied (`frontend/components/ui/dialog.tsx`):** Raised `DialogOverlay` (`z-[200]`) and `DialogContent` (`z-[210]`) above the sticky `AppHeader` (`z-[100]`) and added `max-h-[calc(100dvh-2rem)] overflow-y-auto` after spotting top-edge clipping at `862x554`. Verified post-rebuild at `862x554` (`clippedAtTop=false`).
- **Browser E2E Results (`http://localhost:3000` + dev FastAPI on `127.0.0.1:8000`, test account `phase2_e2e_20261203@example.com`):**
  - Register, Login, and Empty Dashboard (`No notebooks yet`): **PASS**
  - Invalid whitespace title validation + Create dialog Cancel: **PASS**
  - Create notebook + reload persistence: **PASS**
  - Rename/edit notebook + reload persistence: **PASS**
  - Open notebook (`/notebooks/[notebookId]`) + Back to Dashboard: **PASS**
  - Delete confirmation Cancel + Delete confirm + reload persistence: **PASS**
  - Failed delete on backend outage (`Unable to delete notebook. Please try again.`, notebook preserved): **PASS**
  - Backend outage on `/dashboard` reload (recoverable auth error) & client-side `GET /notebooks` outage (`Unable to load notebooks. Please check your connection.` + `Retry`): **PASS**
  - Responsive checks at `1280x800`, `768x1024`, `375x812`, and `862x554` (no horizontal overflow): **PASS**
  - Clicking Dashboard `Retry` after `GET /notebooks` outage was not reported by the browser subagent due to a `429 RESOURCE_EXHAUSTED` quota error on that final turn.
- **Final Checks (`frontend/`):** `npm run lint`, `npx tsc --noEmit`, and `npm run build` all **Passed** (exit code `0`).

---

# Changes — Section G, Phase 3: Notebook Workspace Shell, PDF Sources & Processing Status

## 1. Reusable Antigravity Skill Created
- Installed global Antigravity skill **Frontend Design & React Bits** at `~/.gemini/config/skills/frontend-design-react-bits/`:
  - `SKILL.md`: Enforces `DESIGN.MD` as primary design authority, dependency-aware `TS-TW` component selection, accessibility/reduced-motion rules, and MIT + Commons Clause attribution.
  - `references/catalog.md`: Verified inventory of 223 React Bits `TS-TW` components across 5 categories (`Animations`, `Backgrounds`, `Components`, `Micro`, `TextAnimations`) tagged by zero-dep vs. peer dependencies.
  - `references/patterns-and-adaptation.md`: `DESIGN.MD` token mapping, `LatticeLoader` adaptation example, drag-and-drop upload, and visibility-aware sequential polling patterns.

## 2. Phase 3 Files Added & Modified
- `frontend/lib/api/notebooks.ts`: Added `getNotebook(notebookId, signal?)` (`GET /api/v1/notebooks/{notebook_id}`).
- `frontend/lib/api/sources.ts`: Pure HTTP client functions `listSources`, `uploadSource` (`multipart/form-data` field `file`), and `deleteSource` (`DELETE /api/v1/notebooks/{notebook_id}/sources/{source_id}`).
- `frontend/lib/validators.ts`: Added `MAX_PDF_FILE_SIZE` (`10 MB`), `validatePdfFile()`, and `formatFileSize()`.
- `frontend/components/ui/lattice-loader.tsx`: Adapted zero-dependency React Bits `LatticeLoader` (`TS-TW`, MIT + Commons Clause) to `DESIGN.MD` palette (`#3186FF`, `#1F1F1F`, `#000000`).
- `frontend/hooks/use-source-polling.ts`: Visibility-aware sequential `setTimeout` (`3s`) polling hook with `AbortController` cleanup, `PENDING`/`PROCESSING` activity check, 3-consecutive-error cap, and manual `retryPolling()`.
- `frontend/components/workspace/pdf-upload-zone.tsx`: Drag-and-drop + file-picker PDF upload zone with client-side validation, duplicate-submission lock, and error alerts.
- `frontend/components/workspace/sources-panel.tsx`: Sources list showing filename, metadata, `PENDING`/`PROCESSING`/`COMPLETED`/`FAILED` status (`LatticeLoader`), `FAILED` `error_message` banner, polling-paused retry banner, and `ConfirmDeleteDialog` source deletion.
- `frontend/app/(protected)/notebooks/[notebookId]/page.tsx`: Replaced Phase 2 placeholder with the Notebook Workspace shell (header with `Back to Dashboard`, `title`, `description`, `404`/`422` not-found state, transient outage + `Retry` recovery, `SourcesPanel`, and Phase 4–5 module placeholder aside).

## 3. Verification
- `npm run lint` (`frontend/`): **Passed** (0 errors, 0 warnings).
- `npx tsc --noEmit` (`frontend/`): **Passed** (0 errors).
- `npm run build` (`frontend/`): **Passed** (routes `/`, `/_not-found`, `/dashboard`, `/login`, `/notebooks/[notebookId]`, `/register`).
- **Playwright Chromium E2E (`http://localhost:3000` + dev FastAPI on `127.0.0.1:8000`, test account `phase3_e2e_20261203@example.com`):** **10/10 PASS** (open workspace & empty sources, invalid UUID `422` & missing UUID `404` not-found states, client-side `.txt` & 0-byte `.pdf` validation, `POST /sources` `202` -> `COMPLETED` + polling stop, drag-and-drop corrupt PDF -> `FAILED` with server `error_message`, 3-error polling pause + `Retry status updates` recovery, delete Cancel/Confirm + reload persistence, real backend outage + `Retry` recovery, and `375x812` mobile zero-overflow check).

---

# Changes — Frontend Visual Upgrade, React Bits Adoption & `NotebookLM Lite` Rebrand

## 1. Visual Architecture & Branding (`DESIGN.MD` + React Bits Standard)
- Adopted zero-dependency React Bits (`TS-TW`, MIT + Commons Clause) primitives aligned 1:1 to `DESIGN.MD` tokens (`#FFFFFF`, `#F3F7FB`, `#E9EDF1`, `#1F1F1F`, `#000000`, `#3C4043`, `#45474D`, `#3186FF`; weights 400/500; `24px` card/panel radius; `rounded-full` primary pill CTAs; `prefers-reduced-motion` safety):
  - `frontend/components/ui/dot-grid.tsx`: Canvas 2D spring-physics ambient grid backdrop (`#E9EDF1` / `#3186FF`) behind authentication screens.
  - `frontend/components/ui/spotlight-card.tsx`: Radial pointer/focus spotlight card framing with `DESIGN.MD` shadow elevation (`0 4px 8px rgba(0,0,0,0.05)` / `0 0.5rem 1rem rgba(0,0,0,0.1)` on hover).
  - `frontend/components/ui/shiny-text.tsx`: Subtle `#3186FF` brand glint on the `NotebookLM Lite` wordmark.
  - `frontend/components/ui/magnet.tsx`: Subtle magnetic pointer attraction on primary pill CTAs (`Sign in` / `Create account`, `New Notebook`, `Upload PDF`).
  - `frontend/components/ui/counter.tsx`: `tabular-nums` animated digit counter for notebook and source count badges.
- Added motion-safe `.nb-enter` entrance transition in `frontend/app/globals.css`.
- Rebranded user-facing UI titles and copy from `RAG Notebook Lite` to `NotebookLM Lite` (`frontend/app/layout.tsx`, `frontend/components/layout/app-header.tsx`, `frontend/app/(auth)/layout.tsx`, `frontend/components/auth/auth-form.tsx`, and `frontend/components/ui/lattice-loader.tsx` comment).

## 2. Screen & Component Upgrades
- **Auth & Session Screens (`frontend/app/(auth)/layout.tsx`, `frontend/components/auth/auth-form.tsx`, `frontend/app/(protected)/layout.tsx`, `frontend/components/auth/auth-error-fallback.tsx`):** Added `DotGrid` canvas backdrop, `NotebookLM Lite` brand pill, `SpotlightCard` + `Magnet` framing on login/register forms, `LatticeLoader` loading indicators, and `DESIGN.MD`-styled session recovery fallback.
- **Global Navigation (`frontend/components/layout/app-header.tsx`):** Upgraded sticky header (`z-[100]`) with `Sparkles` icon emblem, `ShinyText` `NotebookLM Lite` wordmark, subtle backdrop blur, and `#F3F7FB` email pill badge.
- **Dashboard (`frontend/app/(protected)/dashboard/page.tsx`, `frontend/components/dashboard/notebook-card.tsx`):** Added `#F3F7FB` header band with `Counter` notebook badge, `Magnet` `New Notebook` CTA, `LatticeLoader` loading state, and `SpotlightCard` notebook cards.
- **Notebook Workspace (`frontend/app/(protected)/notebooks/[notebookId]/page.tsx`, `frontend/components/workspace/sources-panel.tsx`, `frontend/components/workspace/pdf-upload-zone.tsx`):** Upgraded workspace header band, `LatticeLoader` workspace/sources loading states, `Counter` sources badge, `Magnet` `Upload PDF` button, `SpotlightCard` source cards, and `SpotlightCard` `Workspace Modules` panel (`Active` / `Phase 4` / `Phase 5` status pills).

## 3. Verification
- `npm run lint` (`frontend/`): **Passed** (0 errors, 0 warnings).
- `npx tsc --noEmit` (`frontend/`): **Passed** (0 errors).
- `npm run build` (`frontend/`): **Passed** (routes `/`, `/_not-found`, `/dashboard`, `/login`, `/notebooks/[notebookId]`, `/register`).
- **Playwright Chromium Visual & Functional Suite (`http://localhost:3000` + `127.0.0.1:8000`):** **11/11 PASS** (rebranded titles/copy, `DotGrid` canvas rendering, `NotebookLM Lite` header + email pill, Dashboard `Counter`, Workspace `Modules` + `Sources` `Counter`, zero horizontal overflow at `1280x800` & `375x812`, zero `console`/`pageerror` runtime errors; screenshots verified).

---

# Changes — Notes Backend Audit & Global Light/Dark Theme System

## 1. Part A — Notes Backend Audit (Read-Only)
- Verified Notes CRUD routes (`backend/app/api/routes/notes.py`), schemas (`backend/app/schemas/note.py`), ORM/migration (`backend/app/models/note.py`, `backend/alembic/versions/3d839de08adf_create_notes_table.py`), repository (`backend/app/repo/note_repo.py`), synchronous RAG indexing/cleanup (`backend/app/services/note_service.py`, `backend/app/rag/vector_store.py`, `retriever.py`, `context_builder.py`, `citation_validator.py`, `services/chat_service.py`), and `backend/tests/test_notes.py` (**6/6 PASS**). No backend files modified.

## 2. Part B — Global Light/Dark Theme System (`DESIGN.MD` + React Bits)
- **`DESIGN.MD` Dark Tokens:** Updated `themes.dark` and Section 10 Dark Mode entry with the derived dark palette (`#090916` canvas, `#181824` surface, `#242430` surfaceRaised, `#F5F5FE` primary/ink, `#9B9BA6` muted/faint, `#30303B` border, `#4A4A5C` strong border, `#6969FF` hairline/accent, `#8A9EFF` link, `#4141FF` focus ring).
- **Theme State & Zero-Flash Hydration:** Created `frontend/lib/theme/theme-context.tsx` (`ThemeProvider`, `useTheme`, `THEME_INIT_SCRIPT` using `localStorage["notebooklm-theme"]` + `prefers-color-scheme` fallback and `useSyncExternalStore`) and integrated it in `frontend/app/layout.tsx` (`suppressHydrationWarning`).
- **Accessible Theme Toggle:** Created `frontend/components/layout/theme-toggle.tsx` (`size-11` 44px target, Moon/Sun Lucide icons, `"Switch to dark mode"` / `"Switch to light mode"` `aria-label` and `title`), mounted in the top-right corner of `frontend/components/layout/app-header.tsx` and `frontend/app/(auth)/layout.tsx`.
- **Full Token Adaptation:** Added `.dark` token definitions in `frontend/app/globals.css`; adapted UI primitives (`button.tsx`, `card.tsx`, `dialog.tsx`, `input.tsx`, `textarea.tsx`), pages (`app/page.tsx`, `(auth)/layout.tsx`, `(protected)/layout.tsx`, `dashboard/page.tsx`, `notebooks/[notebookId]/page.tsx`), feature components (`auth-form.tsx`, `auth-error-fallback.tsx`, `notebook-card.tsx`, `notebook-form-dialog.tsx`, `confirm-delete-dialog.tsx`, `pdf-upload-zone.tsx`, `sources-panel.tsx`), and React Bits components (`dot-grid.tsx` CSS-var + `MutationObserver` repaint, `spotlight-card.tsx`, `shiny-text.tsx`, `lattice-loader.tsx`, `counter.tsx`).

## 3. Verification
- `npm run lint` (`frontend/`): **Passed** (0 errors, 0 warnings).
- `npx tsc --noEmit` (`frontend/`): **Passed** (0 errors).
- `npm run build` (`frontend/`): **Passed** (routes `/`, `/_not-found`, `/dashboard`, `/login`, `/notebooks/[notebookId]`, `/register`).
- `backend/`: `..\venv\Scripts\python.exe -m pytest tests/test_notes.py -v`: **6/6 Passed**.
- **Playwright Chromium Theme Suite (`http://localhost:3000` + `127.0.0.1:8000`):** **16/16 PASS** (first-visit `prefers-color-scheme: dark` & `light`, `>= 44x44px` toggle target, Light↔Dark toggles, `/login` -> `/register` navigation + reload anti-flash, Dashboard dark surfaces + Dialog dark bg, Workspace dark surfaces + reload persistence, zero console/hydration/page errors, zero horizontal overflow at `1280x800` & `375x812`; Light/Dark screenshots verified).

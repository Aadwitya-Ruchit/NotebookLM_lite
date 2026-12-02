# Architecture Documentation

## 1. High-Level Application Architecture

RAG Notebook Lite is a FastAPI monolith organized into clear vertical layers, backed by PostgreSQL 16 for transactional relational state, Qdrant `v1.18.2` for tenant-scoped vector search, local `sentence-transformers/all-MiniLM-L6-v2` for 384-dimensional embeddings, and an OpenAI-compatible LLM provider for grounded answer generation.

```mermaid
flowchart TB
    Client["HTTP Client / Planned Next.js UI"] --> Corr["CorrelationIdMiddleware (X-Request-ID)"]
    Corr --> BodyLimit["RequestBodySizeLimitMiddleware (1 MiB non-upload cap)"]
    BodyLimit --> RateLimit["RateLimitMiddleware (Sliding-window buckets)"]
    RateLimit --> SecHeaders["SecurityHeadersMiddleware (nosniff, DENY, referrer-policy)"]
    SecHeaders --> CORS["CORSMiddleware (Validated explicit origins)"]
    CORS --> Router["APIRouter (/api/v1)"]
    Router --> Services["Service Layer"]
    Services --> Repos["Repository Layer (SQLAlchemy 2.x)"]
    Services --> RAG["RAG Modules"]
    Repos --> PG["PostgreSQL 16"]
    RAG --> Qdrant["Qdrant Vector Store"]
    RAG --> LLM["OpenAI-Compatible LLM API"]
    Services --> Uploads["UPLOAD_DIR (/app/uploads or local uploads/)"]
```

## 2. Backend Layers & Responsibilities

| Layer | Location | Responsibility |
|---|---|---|
| Middleware & Core | `backend/app/core/` | Settings & startup validation (`config.py`), HS256 JWT & bcrypt (`security.py`), request ID context (`correlation.py`), structured JSON logging & secret redaction (`logger.py`), sliding-window rate limits & JSON body size limit (`rate_limit.py`), safe 5xx error handler (`exceptions.py`), in-memory telemetry (`metrics.py`) |
| API Routers & Deps | `backend/app/api/` | FastAPI endpoints (`routes/`), JWT `HTTPBearer` extraction & active/admin user dependencies (`deps.py`), Pydantic request/response serialization |
| Services | `backend/app/services/` | Business rules, ownership verification, upload validation & quarantine-delete cleanup (`source_service.py`, `notebook_service.py`), note indexing (`note_service.py`), background ingestion orchestration (`ingestion_service.py`, `ingestion_task.py`), RAG chat orchestration (`chat_service.py`) |
| Repositories | `backend/app/repo/` | Parameterized SQLAlchemy queries scoped by `user_id` (`user_repo`, `notebook_repo`, `source_repo`, `note_repo`, `conversation_repo`, `message_repo`) |
| RAG Components | `backend/app/rag/` | PDF text extraction & resource bounds (`document_processor.py`), recursive chunking (`chunker.py`), local embedding cache (`embedding_service.py`), tenant-filtered Qdrant access (`vector_store.py`), retrieval + score thresholding (`retriever.py`), token-budgeted prompt context (`context_builder.py`), inline citation checks (`citation_validator.py`) |
| LLM Abstraction | `backend/app/llm/` | `BaseLLMProvider`, `get_llm_provider()` factory, and `OpenAICompatibleProvider` with timeout & retry/error mapping |

## 3. Authentication & Authorization Flow

1. **Registration (`POST /api/v1/auth/register`):** Validates email and password (`8–128` chars), hashes password with `bcrypt`, rejects duplicate email with `409`.
2. **Login (`POST /api/v1/auth/login`):** Verifies password, returns `PyJWT` HS256 token (`exp = now + 30 min`, `sub = str(user.id)`).
3. **Request Authorization (`get_current_user`):** Extracts `Bearer` token, validates signature & `exp` via `_get_secret_key()`, parses `UUID(sub)`, loads `User` from PostgreSQL, rejects missing/invalid token (`401`) and inactive users (`403`).
4. **Resource Ownership:** Every notebook, source, note, conversation, and chat operation passes `current_user.id` into the service/repository layer. Non-owned or cross-notebook resources return `404`.
5. **Admin Metrics (`require_admin_user`):** `GET /api/v1/metrics` additionally requires `current_user.email.lower() == settings.ADMIN_EMAIL.lower()`, returning `403` otherwise.

## 4. PDF Ingestion Pipeline

```mermaid
sequenceDiagram
    participant C as Client
    participant R as POST /sources
    participant S as source_service
    participant BG as BackgroundTasks (BoundedSemaphore=2)
    participant DP as DocumentProcessor
    participant CH as DocumentChunker
    participant EM as EmbeddingService
    participant Q as Qdrant VectorStore
    participant DB as PostgreSQL

    C->>R: Multipart PDF upload
    R->>S: validate_pdf + read <= 10 MB + check %PDF-
    S->>S: Save UUID file ({source_id}.pdf)
    S->>DB: Insert Source (status=PENDING)
    R-->>C: 202 Accepted (SourceResponse)
    R->>BG: Schedule run_ingestion_task(source_id, user_id, request_id)
    BG->>DB: Guard status != PROCESSING; set PROCESSING
    BG->>DP: Extract pages (<=200 pages, <=2M chars, <=30s)
    DP-->>BG: ExtractedDocument
    BG->>CH: Split per page (800 chars, 150 overlap)
    BG->>EM: Embed chunk texts (384-dim normalized)
    BG->>Q: ensure_collection + delete old vectors if re-ingest + upsert_chunks
    BG->>DB: Update status=COMPLETED
```

## 5. Note Indexing Pipeline

Notes are synchronous (`POST`, `PATCH`, `DELETE`):
- **Create:** `NoteService.create_note()` writes the PostgreSQL `notes` row, splits `"Title: {title}\n\n{content}"` (`chunk_size=800`, `chunk_overlap=150`), embeds chunks via `all-MiniLM-L6-v2`, and upserts to Qdrant with `content_type="note"`, `note_id`, `user_id`, and `notebook_id`. If Qdrant indexing fails, PostgreSQL rolls back so DB and vector store stay consistent.
- **Update:** `NoteService.update_note()` deletes old note vectors, indexes updated chunks, and commits the DB update. If DB commit fails after vector upsert, vectors are cleaned up and re-synced from the prior note state.
- **Delete:** `NoteService.delete_note()` deletes Qdrant note vectors first, then deletes the PostgreSQL row.

## 6. Tenant-Scoped Retrieval, Context, Citations & Persistence

1. **Retrieval (`Retriever.retrieve`):** Rejects empty query, missing `user_id`/`notebook_id`, or `top_k <= 0`. Embeds the query, then calls `VectorStore.search(..., limit=5, score_threshold=0.30)` with a mandatory Qdrant `must` filter matching both `user_id` and `notebook_id`.
2. **Abstention Fallback:** If retrieval returns `0` chunks or `ContextBuilder` produces empty context, `ChatService` skips the LLM call, persists the user question + deterministic abstention reply (`citations=[]`), and returns immediately.
3. **Context Construction (`ContextBuilder.build_context`):** Iterates chunks in score order up to `2500` estimated tokens (`(len(text) + 3) // 4`). Sanitizes `filename` and `title` headers (`[Source: ... | Page: ...]` / `[Note: ... | Note ID: ...]`) by stripping newlines, control chars, and `[` `]` brackets to prevent header injection.
4. **LLM Generation & History:** Loads up to `6` chronological messages (`MAX_HISTORY_MESSAGES = 6`) from the conversation and passes `SYSTEM_PROMPT`, untrusted context block + question in `user_prompt`, and `history` to `OpenAICompatibleProvider.generate(temperature=0.2, max_tokens=1000)`.
5. **Citation Validation & Atomic Persistence:** `validate_inline_citations()` checks inline `[Source: ... | Page: ...]`, `[Source ID: ... | Page: ...]`, and `[Note: ... | Note ID: ...]` markers against retrieved chunks and logs failures (`citation_validation` metric + structured log). Deduplicated source/note metadata references (without raw chunk text) and both `user` and `assistant` messages are committed atomically inside `_persist_chat_turn()`. If LLM generation fails (`LLMTimeoutError` -> `504`, `LLMRateLimitError` -> `503`), no misleading assistant message is persisted.

## 7. Error Handling & Deletion Cleanup

- **Global Handler (`global_exception_handler`):** Maps `LLMTimeoutError` to `504`, `LLMRateLimitError` to `503`, and unexpected exceptions to `500 {"detail": "Internal server error", "status_code": 500, "request_id": ...}` with `X-Request-ID`, never returning tracebacks or secrets.
- **Source & Notebook Deletion:** Both `delete_source_by_id()` and `NotebookService.delete_notebook()` move local files to temporary `.deleting` quarantine paths first, delete Qdrant vectors, commit the PostgreSQL deletion, and only then unlink quarantined files. On Qdrant or DB failure, PostgreSQL rolls back and quarantined files are restored.

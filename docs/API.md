# API Reference

All endpoints are mounted under `/api/v1` (`settings.API_V1_STR`). Interactive OpenAPI documentation is available at `/docs` (`openapi.json` at `/openapi.json`) when the server is running.

- **Authentication:** Protected endpoints require `Authorization: Bearer <jwt_access_token>` (`HTTPBearer`). Missing/invalid/expired tokens return `401`; inactive users (`is_active=False`) return `403`.
- **Rate Limits (per user ID when authenticated, else client IP):**
  - `POST /api/v1/auth/register`: `5/minute`
  - `POST /api/v1/auth/login`: `10/minute`
  - `POST /api/v1/notebooks/{notebook_id}/sources`: `10/minute`
  - `POST /api/v1/notebooks/{notebook_id}/chat`: `20/minute`
  - Exceeding limits returns `429` with `Retry-After` and `X-Request-ID`.
- **Body Size Limit:** Non-upload `POST`/`PUT`/`PATCH` requests exceeding `MAX_JSON_BODY_BYTES` (`1,048,576` bytes) return `413` with `X-Request-ID`.

---

## Health & Observability

### `GET /api/v1/health`
- **Purpose:** Fast application liveness check.
- **Auth:** Public.
- **Response (`200`):** `{"status": "ok"}`.

### `GET /api/v1/health/ready`
- **Purpose:** Dependency readiness check verifying PostgreSQL (`SELECT 1`) and Qdrant (`get_collections()`) without exposing credentials or internal error strings.
- **Auth:** Public.
- **Response (`200`):** `{"status": "ok", "checks": {"database": "ok", "qdrant": "ok"}}`
- **Response (`503`):** `{"status": "degraded", "checks": {"database": "ok"|"error", "qdrant": "ok"|"error"}}`

### `GET /api/v1/metrics`
- **Purpose:** Returns in-process RAG latency percentiles (`latency_ms`), quality indicators (`rag_quality`), and LLM token/error counters (`llm_usage`).
- **Auth:** Required + admin email match (`current_user.email.lower() == settings.ADMIN_EMAIL.lower()`, else `403`).
- **Response (`200`):** JSON metrics summary dictionary.

---

## Authentication (`/api/v1/auth`)

### `POST /api/v1/auth/register`
- **Purpose:** Create a new active user account.
- **Auth:** Public.
- **Request Body (`UserCreate`):** `{"email": EmailStr, "password": str (8..128 chars)}`.
- **Response (`201`, `UserResponse`):** `{"id": UUID, "email": str, "is_active": bool, "created_at": datetime}` (`hashed_password` never returned).
- **Status Codes:** `201` Created, `409` duplicate email, `422` validation error, `429` rate limited.

### `POST /api/v1/auth/login`
- **Purpose:** Authenticate user and issue an HS256 JWT (`30`-minute expiry).
- **Auth:** Public.
- **Request Body (`LoginRequest`):** `{"email": EmailStr, "password": str (1..128 chars)}`.
- **Response (`200`, `Token`):** `{"access_token": str, "token_type": "bearer"}`.
- **Status Codes:** `200` OK, `401` invalid credentials, `422` validation error, `429` rate limited.

### `GET /api/v1/auth/me`
- **Purpose:** Return the authenticated user's profile.
- **Auth:** Required.
- **Response (`200`, `UserResponse`):** `{"id", "email", "is_active", "created_at"}`.
- **Status Codes:** `200` OK, `401` unauthenticated, `403` inactive user.

---

## Notebooks (`/api/v1/notebooks`)

All notebook endpoints derive `user_id` strictly from the JWT and return `404` for non-existent or non-owned notebooks.

### `GET /api/v1/notebooks`
- **Purpose:** List authenticated user's notebooks ordered by `created_at` descending.
- **Auth:** Required.
- **Query Params:** `skip: int = 0` (`>= 0`), `limit: int = 100` (`1..100`).
- **Response (`200`):** `list[NotebookResponse]` (`id`, `user_id`, `title`, `description`, `created_at`, `updated_at`).

### `POST /api/v1/notebooks`
- **Purpose:** Create a notebook owned by the authenticated user.
- **Auth:** Required.
- **Request Body (`NotebookCreate`):** `{"title": str (1..255), "description": str | None (<= 5000)}`.
- **Response (`201`, `NotebookResponse`):** Created notebook.

### `GET /api/v1/notebooks/{notebook_id}`
- **Purpose:** Fetch a single owned notebook.
- **Auth:** Required.
- **Path Param:** `notebook_id: UUID`.
- **Status Codes:** `200` OK, `404` not found / not owned.

### `PATCH /api/v1/notebooks/{notebook_id}`
- **Purpose:** Partially update `title` and/or `description` of an owned notebook.
- **Auth:** Required.
- **Request Body (`NotebookUpdate`):** `{"title": str | None (1..255), "description": str | None (<= 5000)}`.
- **Status Codes:** `200` OK, `404` not found / not owned.

### `DELETE /api/v1/notebooks/{notebook_id}`
- **Purpose:** Delete an owned notebook, cascading to its PostgreSQL sources/notes/conversations/messages, local PDF files, and Qdrant vectors.
- **Auth:** Required.
- **Status Codes:** `204` No Content, `404` not found / not owned.

---

## Sources (`/api/v1/notebooks/{notebook_id}/sources`)

### `POST /api/v1/notebooks/{notebook_id}/sources`
- **Purpose:** Upload a PDF (`<= 10 MB`, `.pdf` extension, `application/pdf` MIME, `%PDF-` header, sanitized filename) and enqueue background RAG ingestion.
- **Auth:** Required (notebook must belong to `current_user`).
- **Request (`multipart/form-data`):** `file: UploadFile`.
- **Response (`202`, `SourceResponse`):** `{"id", "notebook_id", "filename", "file_size", "file_type", "status": "PENDING", "error_message", "created_at", "updated_at"}`.
- **Status Codes:** `202` Accepted, `400` invalid PDF/filename/empty file, `404` notebook not found, `413` >10 MB, `429` rate limited.

### `GET /api/v1/notebooks/{notebook_id}/sources`
- **Purpose:** List sources belonging to an owned notebook.
- **Auth:** Required.
- **Query Params:** `skip: int = 0` (`>= 0`), `limit: int = 100` (`1..100`).
- **Response (`200`):** `list[SourceResponse]`.
- **Status Codes:** `200` OK, `404` notebook not found / not owned.

### `DELETE /api/v1/notebooks/{notebook_id}/sources/{source_id}`
- **Purpose:** Delete an owned source from PostgreSQL, local disk, and Qdrant (verifying both `notebook_id` and `user_id`).
- **Auth:** Required.
- **Status Codes:** `204` No Content, `404` source not found or belongs to another notebook/user.

---

## Notes (`/api/v1/notebooks/{notebook_id}/notes` & `/api/v1/notes`)

### `GET /api/v1/notebooks/{notebook_id}/notes`
- **Purpose:** List notes for an owned notebook.
- **Auth:** Required.
- **Response (`200`):** `list[NoteResponse]` (`id`, `notebook_id`, `user_id`, `title`, `content`, `created_at`, `updated_at`).

### `POST /api/v1/notebooks/{notebook_id}/notes`
- **Purpose:** Create a note and synchronously index its chunks into Qdrant.
- **Auth:** Required.
- **Request Body (`NoteCreate`):** `{"title": str (1..255), "content": str (1..200000)}`.
- **Response (`201`, `NoteResponse`):** Created note.

### `GET /api/v1/notebooks/{notebook_id}/notes/{note_id}` and `GET /api/v1/notes/{note_id}`
- **Purpose:** Retrieve an owned note (with optional `notebook_id` scope enforcement on the nested route).
- **Auth:** Required.
- **Status Codes:** `200` OK, `404` not found / not owned / wrong notebook.

### `PATCH /api/v1/notebooks/{notebook_id}/notes/{note_id}` and `PATCH /api/v1/notes/{note_id}`
- **Purpose:** Update an owned note and re-index its Qdrant vectors.
- **Auth:** Required.
- **Request Body (`NoteUpdate`):** `{"title": str | None (1..255), "content": str | None (1..200000)}`.
- **Status Codes:** `200` OK, `404` not found / not owned / wrong notebook.

### `DELETE /api/v1/notebooks/{notebook_id}/notes/{note_id}` and `DELETE /api/v1/notes/{note_id}`
- **Purpose:** Delete an owned note and its Qdrant vectors.
- **Auth:** Required.
- **Status Codes:** `204` No Content, `404` not found / not owned / wrong notebook.

---

## Conversations & Messages

### `GET /api/v1/notebooks/{notebook_id}/conversations`
- **Purpose:** List conversations for an owned notebook ordered by `updated_at` descending.
- **Auth:** Required.
- **Response (`200`):** `list[ConversationResponse]` (`id`, `notebook_id`, `user_id`, `title`, `created_at`, `updated_at`).

### `POST /api/v1/notebooks/{notebook_id}/conversations`
- **Purpose:** Create a new conversation in an owned notebook.
- **Auth:** Required.
- **Request Body (`ConversationCreate | None`):** Optional `{"title": str | None (<= 255)}`.
- **Response (`201`, `ConversationResponse`):** Created conversation.

### `GET /api/v1/conversations/{conversation_id}/messages` and `GET /api/v1/notebooks/{notebook_id}/conversations/{conversation_id}/messages`
- **Purpose:** List messages in an owned conversation in chronological order (`created_at`, role tie-breaker, `id`).
- **Auth:** Required.
- **Response (`200`):** `list[MessageResponse]` (`id`, `conversation_id`, `role`, `content`, `citations`, `created_at`).
- **Status Codes:** `200` OK, `404` conversation not found / not owned / wrong notebook.

### `DELETE /api/v1/conversations/{conversation_id}` and `DELETE /api/v1/notebooks/{notebook_id}/conversations/{conversation_id}`
- **Purpose:** Delete an owned conversation and cascade-delete all its messages.
- **Auth:** Required.
- **Status Codes:** `204` No Content, `404` not found / not owned / wrong notebook.

---

## Grounded Chat

### `POST /api/v1/notebooks/{notebook_id}/chat`
- **Purpose:** Answer a question grounded in the owned notebook's sources and notes, creating or continuing a conversation and persisting both turns.
- **Auth:** Required.
- **Request Body (`ChatRequest`):** `{"message": str (1..10000, stripped), "conversation_id": UUID | None}`.
- **Response (`200`, `ChatResponse`):** `{"answer": str, "sources": list[SourceReference], "conversation_id": UUID | None}` (`SourceReference` includes `type`, `source_id`/`note_id`, `filename`/`title`, `page`, `score`).
- **Status Codes:** `200` OK, `404` notebook or conversation not found / wrong notebook, `422` validation error (including empty/whitespace-only message), `429` rate limited, `503` LLM rate limit error, `504` LLM timeout.

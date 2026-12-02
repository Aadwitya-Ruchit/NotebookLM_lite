# Database and Qdrant Design

## 1. PostgreSQL Schema

All relational models reside in `backend/app/models/` and use `UUID(as_uuid=True)` primary keys and timezone-aware UTC timestamps.

```mermaid
erDiagram
    users ||--o{ notebooks : "owns (cascade)"
    notebooks ||--o{ sources : "contains (cascade)"
    notebooks ||--o{ notes : "contains (cascade)"
    notebooks ||--o{ conversations : "contains (cascade)"
    conversations ||--o{ messages : "contains (cascade)"
    users ||--o{ sources : "user_id"
    users ||--o{ notes : "user_id"
    users ||--o{ conversations : "user_id"

    users {
        uuid id PK
        string email UK "index, <=255"
        string hashed_password "<=255"
        boolean is_active "default true"
        timestamptz created_at
        timestamptz updated_at
    }
    notebooks {
        uuid id PK
        uuid user_id FK "users.id, index"
        string title "<=255"
        text description "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    sources {
        uuid id PK
        uuid notebook_id FK "notebooks.id, index"
        uuid user_id FK "users.id, index"
        string filename "<=255"
        string file_path "<=500"
        integer file_size
        string file_type "default pdf"
        string status "PENDING|PROCESSING|COMPLETED|FAILED"
        text error_message "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    notes {
        uuid id PK
        uuid notebook_id FK "notebooks.id, index"
        uuid user_id FK "users.id, index"
        string title "<=255"
        text content
        timestamptz created_at
        timestamptz updated_at
    }
    conversations {
        uuid id PK
        uuid notebook_id FK "notebooks.id, index"
        uuid user_id FK "users.id, index"
        string title "nullable, <=255"
        timestamptz created_at
        timestamptz updated_at
    }
    messages {
        uuid id PK
        uuid conversation_id FK "conversations.id, index"
        string role "user|assistant|system"
        text content
        jsonb citations "default []"
        timestamptz created_at
    }
```

### Key Indexes & Ownership Constraints

- `users.email`: Unique index (`unique=True, index=True`).
- Tenant & parent foreign keys indexed across all child tables: `notebooks.user_id`, `sources.notebook_id`, `sources.user_id`, `notes.notebook_id`, `notes.user_id`, `conversations.notebook_id`, `conversations.user_id`, `messages.conversation_id`.
- `messages.citations`: PostgreSQL `JSONB` storing deduplicated `SourceReference` metadata dictionaries (`[]` for user turns and abstention fallbacks).

### Alembic Migration Workflow

Four linear migrations exist in `backend/alembic/versions/` (`target_metadata = Base.metadata` in `backend/alembic/env.py`):

1. `fbd5241fddcd` — `create_users_and_notebooks_tables`
2. `42629b50f6d4` — `create_sources_table`
3. `3d839de08adf` — `create_notes_table`
4. `8b2099a52ce8` — `create_conversations_and_messages_tables`

Verification commands (from `backend/`):
```powershell
python -m alembic current
python -m alembic heads
python -m alembic check
python -m alembic upgrade head
```
In `docker-compose.prod.yml`, migrations execute in a dedicated one-shot `migrate` service (`restart: "no"`) before `backend` starts (`condition: service_completed_successfully`), preventing concurrent migration races across restarts.

---

## 2. Qdrant Vector Store Design

- **Collection Name:** `settings.QDRANT_COLLECTION` (`rag_notebook_chunks` in dev, `rag_notebook_prod_chunks` in production Compose; ephemeral `test_chunks_<hex>` collections during tests).
- **Embedding Model & Vector Config:** `sentence-transformers/all-MiniLM-L6-v2`, `384` dimensions, `COSINE` distance, L2-normalized vectors (`normalize_embeddings=True`).
- **Payload Indexes (`PayloadSchemaType.KEYWORD`):** Created idempotently in `VectorStore.ensure_collection()` for `user_id`, `notebook_id`, `source_id`, `note_id`, and `content_type`.

### Payload Metadata Structure

`VectorStore.upsert_chunks()` overwrites ownership keys (`user_id`, `notebook_id`, `content_type`, and `source_id` or `note_id`) from trusted server-side UUID arguments so untrusted payload keys cannot spoof ownership:

- **PDF Source Chunks (`content_type = "source"`):**
  - `text` (chunk text), `user_id` (str UUID), `notebook_id` (str UUID), `source_id` (str UUID), `content_type` (`"source"`), `source_type` (`"pdf"`), `page` (1-based int), `chunk_index` (int), `filename` (sanitized str). `note_id` is stripped if present.
- **Note Chunks (`content_type = "note"`):**
  - `text` (chunk text), `user_id` (str UUID), `notebook_id` (str UUID), `note_id` (str UUID), `content_type` (`"note"`), `title` (str), `chunk_index` (int). `source_id` is stripped if present.

### Mandatory Tenant Filtering & Cleanup Behavior

- **Search (`VectorStore.search`):** Raises `ValueError` if `user_id` or `notebook_id` is missing, and always passes a Qdrant `must` filter requiring exact matches on `user_id` and `notebook_id`, with optional `score_threshold` (`settings.RETRIEVAL_SCORE_THRESHOLD = 0.30`).
- **Source Deletion (`delete_source_chunks`):** Deletes points matching `user_id` + `notebook_id` + `source_id`.
- **Note Deletion (`delete_note_chunks`):** Deletes points matching `user_id` + `notebook_id` + `note_id` + `content_type="note"`.
- **Notebook Deletion (`delete_notebook_chunks`):** Deletes all points matching `user_id` + `notebook_id`.
- **Re-ingestion & Failure Cleanup:** `IngestionService.prepare_chunks_from_source()` rejects concurrent `PROCESSING` runs with `409`, deletes prior `source_id` vectors before re-upserting on `COMPLETED`/`FAILED` re-runs, and calls `delete_source_chunks()` in its `except` block if any ingestion step fails.

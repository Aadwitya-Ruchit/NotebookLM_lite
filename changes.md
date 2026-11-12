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

### C. Known Limitations Documented
- Current no-context fallback is deterministic only on empty chunks or empty context.
- Irrelevant but non-empty retrieved chunks still reach the LLM.
- Prompt-based abstention is not guaranteed across all queries or models.
- No cosine similarity threshold should be introduced without a separate calibration task.

---

## 3. Verification
- Groundedness judge tests (`pytest tests/eval/test_groundedness_judge.py -v`): **19 passed, 1 deselected in 12.43s**.
- Full evaluation suite (`pytest tests/eval/ -v`): **51 passed, 1 deselected in 37.71s**.
- Combined CLI summary executed cleanly without `--run-judge` (zero external LLM calls).






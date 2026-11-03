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

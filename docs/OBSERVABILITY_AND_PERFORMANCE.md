# Observability & Performance

Implementation spans `backend/app/core/correlation.py`, `backend/app/core/logger.py`, `backend/app/core/metrics.py`, `backend/app/api/routes/metrics.py`, and instrumentation inside `Retriever`, `ContextBuilder`, `OpenAICompatibleProvider`, `ChatService`, and `run_ingestion_task`.

## 1. Request Correlation & Structured Logging

- **`X-Request-ID` Propagation (`CorrelationIdMiddleware`):** Accepts a validated client `X-Request-ID` or generates a UUIDv4, stores it in `request_id_var` (`contextvars`), attaches it to every HTTP response header (`X-Request-ID`), and forwards it into background `run_ingestion_task(request_id=...)` execution.
- **Structured JSON Logging (`JSONFormatter` & `log_event`):** Outputs single-line JSON logs to stdout/stderr (`timestamp`, `level`, `logger`, `event`, `request_id`, `notebook_id`, `duration_ms`, `status`, `endpoint`, `metadata`).
- **Secret Redaction (`redact_secrets`):** Masks `Bearer` tokens, URL credentials (`://user:pass@`), `sk-/pk-/api_` keys, and sensitive dict keys (`password`, `hashed_password`, `api_key`, `secret`, `secret_key`, `authorization`, `token`, `access_token`) before serialization. Raw exception tracebacks are omitted from structured `exc_info` metadata (`error_type` and `status_code` only).

## 2. Stage-Level Timings, Token Usage & Quality Metrics

`GET /api/v1/metrics` (admin-only via `require_admin_user`) returns `metrics_collector.get_summary()` with thread-safe (`threading.Lock`) bounded latency reservoirs and counters:

- **`latency_ms` (`count`, `avg`, `p50`, `p95`, `min`, `max`):** `chat_total`, `query_embedding`, `vector_retrieval`, `context_building`, `llm_generation`, `citation_validation`.
- **`rag_quality`:** `total_chat_requests`, `successful_chat_requests`, `failed_chat_requests`, `chat_failure_rate`, `empty_retrieval_count`, `empty_retrieval_rate`, `empty_context_count`, `empty_context_rate`, `total_chunks_retrieved`, `avg_chunks_per_search`, `total_context_tokens_estimated`, `avg_estimated_tokens_per_context`, and `citation_validation` (`total_validated`, `passed_count`, `failure_count`, `failure_rate`, `failure_reasons`).
- **`llm_usage`:** `total_llm_requests`, `successful_llm_requests`, `failed_llm_requests`, `llm_failure_rate`, `error_categories`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `usage_unavailable_count`.

## 3. Measured Benchmark Results (`backend/reports/rag_performance_report.md`)

Generated at `2026-12-02T10:51:55.209841+00:00` using a deterministic zero-latency stub LLM (`mock_stub`), `20` requests per scenario, `RATE_LIMIT_ENABLED=False`, `sentence-transformers/all-MiniLM-L6-v2` (`384` dims), isolated test PostgreSQL, and ephemeral Qdrant (`13` seeded chunks):

| Concurrency | Requests | Wall Time (s) | Throughput (req/s) | Errors | Client Avg (ms) | Client P50 (ms) | Client P95 (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| `1` | `20` | `7.237` | `2.76` | `0` | `361.78` | `361.20` | `383.34` |
| `4` | `20` | `3.481` | `5.75` | `0` | `681.53` | `687.78` | `780.96` |

### Stage-Level Breakdown (`Concurrency = 1` vs `4`)

- **Concurrency `1`:** `chat_total` avg `44.92 ms` (`P95 65.0 ms`), `query_embedding` avg `13.44 ms`, `vector_retrieval` avg `12.44 ms`, `context_building` avg `0.02 ms`.
- **Concurrency `4`:** `chat_total` avg `104.03 ms` (`P95 190.08 ms`), `query_embedding` avg `66.47 ms`, `vector_retrieval` avg `16.51 ms`, `context_building` avg `0.02 ms`.
- **`llm_generation` & tokens:** `count=0` / `tokens=0` in this benchmark because `_StubLLMProvider` was used.

## 4. Benchmark Environment & Limitations

- Executed in-process via FastAPI `TestClient` rather than external TCP/Uvicorn sockets.
- `RATE_LIMIT_ENABLED` was disabled during measurement.
- Real-world end-to-end chat latency and throughput will be governed by external LLM provider network latency (`LLM_TIMEOUT=30.0`s) rather than local embedding (`~13–66 ms`) or Qdrant search (`~12–16 ms`).
- `MetricsCollector` is process-local in-memory; metrics reset on container restart and are not aggregated across multiple replicas.

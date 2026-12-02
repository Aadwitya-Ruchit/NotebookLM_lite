# RAG Pipeline Performance Benchmark Report

- **Generated At (UTC):** `2026-12-02T10:51:55.209841+00:00`
- **LLM Mode:** `mock_stub` (`provider=stub`, `model=stub-deterministic-v1`)
- **Requests per Scenario:** `20` | **Concurrencies:** `[1, 4]`
- **Embedding Model:** `sentence-transformers/all-MiniLM-L6-v2` (384 dims)
- **Rate Limiting Enabled:** `False`

## Scenario Summary

| Concurrency | Requests | Wall Time (s) | Throughput (req/s) | Errors | Error Rate | Client Avg (ms) | Client P50 (ms) | Client P95 (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 20 | 7.237 | 2.76 | 0 | 0.00% | 361.78 | 361.2 | 383.34 |
| 4 | 20 | 3.481 | 5.75 | 0 | 0.00% | 681.53 | 687.78 | 780.96 |

## Stage-Level Latency & Usage (Concurrency = 1)

| Stage | Count | Avg (ms) | P50 (ms) | P95 (ms) | Min (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| chat_total | 20 | 44.92 | 43.07 | 65.0 | 33.59 | 65.74 |
| query_embedding | 20 | 13.44 | 12.74 | 14.35 | 10.99 | 24.15 |
| vector_retrieval | 20 | 12.44 | 10.79 | 27.49 | 8.96 | 28.1 |
| context_building | 20 | 0.02 | 0.02 | 0.03 | 0.02 | 0.03 |
| llm_generation | 0 | None | None | None | None | None |

- **Token Usage:** prompt=0, completion=0, total=0, unavailable_count=0
- **LLM Requests / Failures:** total=0, failed=0, error_categories={}

## Stage-Level Latency & Usage (Concurrency = 4)

| Stage | Count | Avg (ms) | P50 (ms) | P95 (ms) | Min (ms) | Max (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| chat_total | 20 | 104.03 | 83.03 | 190.08 | 45.84 | 197.6 |
| query_embedding | 20 | 66.47 | 51.86 | 151.39 | 17.41 | 166.89 |
| vector_retrieval | 20 | 16.51 | 13.95 | 24.47 | 11.15 | 35.11 |
| context_building | 20 | 0.02 | 0.02 | 0.02 | 0.02 | 0.03 |
| llm_generation | 0 | None | None | None | None | None |

- **Token Usage:** prompt=0, completion=0, total=0, unavailable_count=0
- **LLM Requests / Failures:** total=0, failed=0, error_categories={}

## Limitations

- Requests ran in-process via FastAPI TestClient rather than over external TCP/uvicorn sockets.
- Rate limiting was disabled during throughput measurement (RATE_LIMIT_ENABLED=False).
- Isolated test PostgreSQL database and ephemeral Qdrant collection (13 seeded chunks) were used.
- LLM generation used a zero-latency deterministic stub (_StubLLMProvider); llm_generation stage latency and token usage are unavailable/not measured here.

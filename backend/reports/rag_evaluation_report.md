# RAG Pipeline Evaluation Report

- **Generated At (UTC):** `2026-12-02T10:09:54.015705+00:00`
- **Dataset Version:** `1.0` (18 questions: 15 answerable, 3 unanswerable)
- **Embedding Model:** `sentence-transformers/all-MiniLM-L6-v2` (384 dims, cosine)
- **Chunker / Context:** `chunk_size=800`, `chunk_overlap=150`, `context_max_tokens=2500`, `max_history_messages=6`
- **K Values Evaluated:** `[3, 5]` (Judge `top_k=5`)

## Retrieval Evaluation (Answerable Questions)

| Metric | @ K=3 | @ K=5 |
| --- | ---: | ---: |
| Hit Rate | 100.00% | 100.00% |
| Recall | 100.00% | 100.00% |
| Precision | 53.33% | 32.00% |
| MRR | 1.0000 | 1.0000 |

- **Unanswerable Retrieval:** total=3, zero_chunks=0, with_chunks=3
- **Deterministic Citation Checks:** 15/15 passed (`inline_supported=False`)
- **Empty-Context Abstention Fallback:** `fallback_verified=True`

## LLM-as-a-Judge Evaluation

- **Provider / Model:** `aicredits` / `gpt-4o-mini`
- **Evaluated At (UTC):** `2026-12-02T10:09:54.015705+00:00`
- **Questions Attempted / Succeeded / Failed:** 15 / 15 / 0
- **Citation Failures:** 0

| Dimension | Average Score (0.0–1.0) |
| --- | ---: |
| Faithfulness | 1.0000 |
| Answer Relevance | 1.0000 |
| Context Precision | 0.9867 |

### Per-Question Judge Results

| ID | Status | Faithfulness | Answer Relevance | Context Precision | Citation Valid | Notes |
| --- | --- | ---: | ---: | ---: | --- | --- |
| q01 | ok | 1.00 | 1.00 | 1.00 | True | The generated answer accurately reflects the information from the retrieved context regarding the default MemTable size threshold in NebulaDB. |
| q02 | ok | 1.00 | 1.00 | 1.00 | True | The generated answer accurately reflects the information provided in the retrieved context regarding the follower heartbeat interval in the Starlight Consensus protocol. |
| q03 | ok | 1.00 | 1.00 | 1.00 | True | The generated answer accurately reflects the information provided in the retrieved context regarding the Recovery Time Objective (RTO) and Recovery Point Objective (RPO) during disaster recovery. |
| q04 | ok | 1.00 | 1.00 | 0.80 | True | All factual claims in the generated answer are directly supported by the retrieved context. |
| q05 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context. |
| q06 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are supported by the retrieved context. The mention of the Starlight Consensus Protocol as an optimized Raft implementation is directly supported by the first source, and the claim about automated hourly snapshots is supported by the third source. |
| q07 | ok | 1.00 | 1.00 | 1.00 | True | Every factual claim in the generated answer is directly supported by the retrieved context. |
| q08 | ok | 1.00 | 1.00 | 1.00 | True | The generated answer accurately states the administrative command for forcing immediate Level 0 SSTable compaction, which is directly supported by the retrieved context. |
| q09 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context regarding the minimum node count and resource requirements for a production NebulaDB cluster. |
| q10 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims about the four role tiers in NebulaDB's role-based access control system are directly supported by the retrieved context. |
| q11 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context. |
| q12 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context. |
| q13 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context. |
| q14 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context. |
| q15 | ok | 1.00 | 1.00 | 1.00 | True | All factual claims in the generated answer are directly supported by the retrieved context. |

## Dataset & Evaluation Limitations

- Small synthetic NebulaDB corpus (10 pre-chunked PDF passages + 3 note passages = 13 vectors total).
- Evaluation corpus uses pre-chunked passages rather than end-to-end pypdf extraction of binary PDFs.
- Precision@K uses fixed K in the denominator (relevant_retrieved / K), capping max precision at expected_count / K (53.33% @ K=3, 32.00% @ K=5).
- No-context fallback is deterministic only on empty chunks or empty context; irrelevant non-empty chunks still reach the LLM.
- Prompt-based abstention is not guaranteed across all unanswerable queries or models; no similarity threshold is applied without calibration.
- Inline text-span citation verification is unsupported; citation validation verifies metadata membership against retrieved chunks.

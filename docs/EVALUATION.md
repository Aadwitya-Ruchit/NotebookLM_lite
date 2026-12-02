# RAG Evaluation Methodology & Measured Results

All evaluation artifacts live in `backend/tests/eval/` and generated reports live in `backend/reports/rag_evaluation_report.{md,json}` and `backend/reports/rag_b1_evaluation_report.{md,json}`.

## 1. Golden Dataset & Corpus

- **Dataset (`backend/tests/eval/eval_dataset.json`, v1.0):** `18` queries (`15` answerable, `3` unanswerable).
- **Synthetic Corpus (`backend/tests/eval/corpus.py`):** `13` pre-chunked NebulaDB passages (`10` PDF source chunks + `3` note chunks) indexed into an isolated ephemeral Qdrant collection using `sentence-transformers/all-MiniLM-L6-v2` (`384` dims, cosine).
- **Chunker / Context Settings:** `chunk_size=800`, `chunk_overlap=150`, `context_max_tokens=2500`, `max_history_messages=6`.

## 2. Retrieval Metrics & Ground Truth

- **Hit Rate@K:** Fraction of answerable queries with at least one expected chunk ID in the top-`K` retrieved results.
- **Recall@K:** Average fraction of expected relevant chunks retrieved in the top-`K`.
- **Precision@K:** `relevant_retrieved / K` (with fixed `K` in the denominator, max achievable precision is `expected_count / K`).
- **MRR:** Mean Reciprocal Rank of the first relevant chunk.

### Measured Baseline vs Calibrated Retrieval (`RETRIEVAL_SCORE_THRESHOLD`)

| Cutoff | Metric | Section B (`None`) — `2026-12-02T10:09:54Z` | Section B.1 (`0.30`) — `2026-12-02T11:21:04Z` |
|---|---|---:|---:|
| `K=3` | Hit Rate | `100.00%` | `100.00%` |
| `K=3` | Recall | `100.00%` | `100.00%` |
| `K=3` | Precision | `53.33%` | `53.33%` |
| `K=3` | MRR | `1.0000` | `1.0000` |
| `K=5` | Hit Rate | `100.00%` | `100.00%` |
| `K=5` | Recall | `100.00%` | `100.00%` |
| `K=5` | Precision | `32.00%` | `32.00%` |
| `K=5` | MRR | `1.0000` | `1.0000` |

### Threshold Sweep Summary (`backend/reports/rag_b1_evaluation_report.md`)

- `0.00`: `100.00%` Recall@5, `75/75` answerable chunks kept, `0/3` unanswerable abstained.
- **`0.30` (selected noise floor):** `100.00%` Recall@5, `61/75` answerable chunks kept, `0` answerable hit failures, `0/3` unanswerable abstained.
- `0.42`: `90.00%` Recall@5, `1/3` unanswerable abstained.
- `0.55`: `66.67%` Recall@5, `4` answerable hit failures (`q05`, `q07`, `q13`, `q15`), `3/3` unanswerable abstained.

Because cutting off unanswerable queries via cosine similarity alone (`0.55`) drops answerable Recall@5 to `66.67%`, `RETRIEVAL_SCORE_THRESHOLD=0.30` was chosen as a noise floor while prompt-level abstention handles out-of-scope chunks above `0.30`.

## 3. Citation Validation & LLM-as-a-Judge Results

- **Section B Deterministic Metadata Citation Checks (`2026-12-02T10:09:54Z`):** `15/15` passed (`inline_supported=False` at that checkpoint); empty-context abstention fallback verified (`fallback_verified=True`).
- **Section B LLM-as-a-Judge (`aicredits` / `gpt-4o-mini`, `top_k=5`, `15/15` attempted, `0` failed, `0` citation failures):**
  - **Faithfulness:** `1.0000`
  - **Answer Relevance:** `1.0000`
  - **Context Precision:** `0.9867` (`q04=0.80`, all other 14 questions `1.00`)
- **Section B.1 Runtime Inline Citation Validator (`backend/app/rag/citation_validator.py`, offline audit on saved Section B answers):**
  - Passed `14/15`, flagged `1/15` (`q12`: `invalid_source_reference` due to malformed mixed `[Source: ... / Note ID: ...]` marker).
  - *Note:* Live LLM-as-a-judge (`eval_judge` marker in `pytest.ini`) is opt-in and deselected in standard CI/local pytest runs (`addopts = -m "not eval_judge"`).

## 4. Limitations & Caveats

- Small synthetic NebulaDB corpus (`13` pre-chunked passages) rather than end-to-end `pypdf` extraction of large binary PDFs.
- Precision@K denominator is fixed `K`, capping maximum precision below `100%` when fewer than `K` relevant chunks exist.
- Deterministic abstention is only guaranteed when `0` chunks pass retrieval/context building; unanswerable queries with chunks scoring `>= 0.30` rely on `SYSTEM_PROMPT` abstention.
- Runtime inline citation validation checks marker format, retrieved chunk membership, and lexical/numeric overlap; it is not semantic NLI entailment.

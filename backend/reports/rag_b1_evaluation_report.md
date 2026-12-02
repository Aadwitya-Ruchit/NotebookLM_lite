# Section B.1 — Calibration & Runtime Citation Validation Report

- **Generated At (UTC):** `2026-12-02T11:21:04.372734+00:00`
- **Selected Threshold (`RETRIEVAL_SCORE_THRESHOLD`):** `0.3` (noise floor; `all-MiniLM-L6-v2` cosine)

## Before / After Retrieval Metrics (18-Query Golden Dataset)

| Cutoff | Metric | Before (`None`) | After (`0.30`) |
| --- | --- | ---: | ---: |
| K=3 | Hit Rate | 100.00% | 100.00% |
| K=3 | Recall | 100.00% | 100.00% |
| K=3 | Precision | 53.33% | 53.33% |
| K=3 | MRR | 1.0000 | 1.0000 |
| K=5 | Hit Rate | 100.00% | 100.00% |
| K=5 | Recall | 100.00% | 100.00% |
| K=5 | Precision | 32.00% | 32.00% |
| K=5 | MRR | 1.0000 | 1.0000 |

## Threshold Sweep (15 Answerable + 3 Unanswerable)

| Threshold | K=3 Hit Rate | K=3 Recall | K=5 Hit Rate | K=5 Recall | Answerable Chunks Kept (/75) | Answerable Hit Failures | Unanswerable Abstained (/3) |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 0.00 | 100.00% | 100.00% | 100.00% | 100.00% | 75 | None | 0/3 |
| 0.25 | 100.00% | 100.00% | 100.00% | 100.00% | 66 | None | 0/3 |
| 0.30 | 100.00% | 100.00% | 100.00% | 100.00% | 61 | None | 0/3 |
| 0.35 | 100.00% | 96.67% | 100.00% | 96.67% | 54 | None | 0/3 |
| 0.40 | 100.00% | 93.33% | 100.00% | 93.33% | 48 | None | 0/3 |
| 0.42 | 100.00% | 90.00% | 100.00% | 90.00% | 45 | None | 1/3 |
| 0.45 | 93.33% | 80.00% | 93.33% | 80.00% | 35 | ['q05'] | 1/3 |
| 0.50 | 80.00% | 70.00% | 80.00% | 70.00% | 26 | ['q05', 'q13', 'q15'] | 1/3 |
| 0.55 | 73.33% | 66.67% | 73.33% | 66.67% | 18 | ['q05', 'q07', 'q13', 'q15'] | 3/3 |

## Offline Audit of Runtime Inline Citation Validator on Saved Section B LLM Answers

- **Source:** `reports/rag_evaluation_report.json` (`gpt-4o-mini`, no extra LLM calls)
- **Passed / Failed:** 14/15 passed, 1/15 flagged

| Question ID | Valid | Citations | Failure Categories | Errors |
| --- | --- | ---: | --- | --- |
| q01 | True | 1 | None | None |
| q02 | True | 1 | None | None |
| q03 | True | 1 | None | None |
| q04 | True | 2 | None | None |
| q05 | True | 1 | None | None |
| q06 | True | 2 | None | None |
| q07 | True | 2 | None | None |
| q08 | True | 1 | None | None |
| q09 | True | 1 | None | None |
| q10 | True | 1 | None | None |
| q11 | True | 2 | None | None |
| q12 | False | 2 | invalid_source_reference | Malformed citation marker: [Source: Production Cluster Deployment Checklist / Note ID: cd857633-fa54-49f0-a935-4ff62ddbef08] |
| q13 | True | 2 | None | None |
| q14 | True | 2 | None | None |
| q15 | True | 2 | None | None |

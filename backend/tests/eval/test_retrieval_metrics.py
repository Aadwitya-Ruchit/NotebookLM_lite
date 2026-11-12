"""Unit and integration tests for retrieval metric calculations."""

import pytest
from uuid import uuid4

from tests.eval.conftest import EvalEnvironment
from tests.eval.evaluate_retrieval import (
    aggregate_retrieval_metrics,
    evaluate_question_retrieval,
    evaluate_retrieval,
    format_retrieval_report,
    get_chunk_identity,
    get_expected_chunk_identity,
)


def test_chunk_identity_extraction_pdf_source():
    """Verify composite identity extraction for PDF sources: (source, source_id, page, chunk_index)."""
    source_id = str(uuid4())
    metadata = {
        "content_type": "source",
        "source_id": source_id,
        "page": 2,
        "chunk_index": 3,
        "filename": "guide.pdf",
    }
    identity = get_chunk_identity(metadata)
    assert identity == ("source", source_id, 2, 3)

    expected_def = {
        "source_id": source_id,
        "page": 2,
        "chunk_index": 3,
    }
    expected_identity = get_expected_chunk_identity(expected_def)
    assert expected_identity == identity


def test_chunk_identity_extraction_note():
    """Verify composite identity extraction for notes: (note, note_id, chunk_index)."""
    note_id = str(uuid4())
    metadata = {
        "content_type": "note",
        "note_id": note_id,
        "chunk_index": 0,
        "title": "Checklist",
    }
    identity = get_chunk_identity(metadata)
    assert identity == ("note", note_id, 0)

    expected_def = {
        "note_id": note_id,
        "chunk_index": 0,
    }
    expected_identity = get_expected_chunk_identity(expected_def)
    assert expected_identity == identity


def test_all_relevant_chunks_retrieved():
    """All expected chunks are retrieved in top K results."""
    s_id = str(uuid4())
    expected = [
        {"source_id": s_id, "page": 1, "chunk_index": 0},
        {"source_id": s_id, "page": 1, "chunk_index": 1},
    ]
    retrieved = [
        {"text": "t1", "metadata": {"source_id": s_id, "page": 1, "chunk_index": 0}},
        {"text": "t2", "metadata": {"source_id": s_id, "page": 1, "chunk_index": 1}},
        {"text": "t3", "metadata": {"source_id": s_id, "page": 2, "chunk_index": 2}},
    ]

    res = evaluate_question_retrieval(expected, retrieved, k=3)

    assert res["hit"] == 1.0
    assert res["recall"] == 1.0
    assert res["precision"] == 2 / 3
    assert res["reciprocal_rank"] == 1.0
    assert res["first_relevant_rank"] == 1
    assert res["relevant_count"] == 2


def test_no_relevant_chunks_retrieved():
    """Zero expected chunks are found in top K results."""
    s_id = str(uuid4())
    other_id = str(uuid4())
    expected = [{"source_id": s_id, "page": 1, "chunk_index": 0}]
    retrieved = [
        {"text": "other", "metadata": {"source_id": other_id, "page": 1, "chunk_index": 0}},
        {"text": "other2", "metadata": {"source_id": other_id, "page": 2, "chunk_index": 1}},
    ]

    res = evaluate_question_retrieval(expected, retrieved, k=3)

    assert res["hit"] == 0.0
    assert res["recall"] == 0.0
    assert res["precision"] == 0.0
    assert res["reciprocal_rank"] == 0.0
    assert res["first_relevant_rank"] is None
    assert res["relevant_count"] == 0


def test_first_relevant_chunk_at_rank_1():
    """First relevant chunk appears at rank 1 -> MRR = 1.0."""
    s_id = str(uuid4())
    expected = [{"source_id": s_id, "page": 1, "chunk_index": 0}]
    retrieved = [
        {"text": "match", "metadata": {"source_id": s_id, "page": 1, "chunk_index": 0}},
        {"text": "unrelated", "metadata": {"source_id": str(uuid4()), "page": 1, "chunk_index": 0}},
    ]

    res = evaluate_question_retrieval(expected, retrieved, k=2)

    assert res["hit"] == 1.0
    assert res["reciprocal_rank"] == 1.0
    assert res["first_relevant_rank"] == 1


def test_first_relevant_chunk_at_rank_3():
    """First relevant chunk appears at rank 3 -> Reciprocal rank = 1/3."""
    s_id = str(uuid4())
    expected = [{"source_id": s_id, "page": 1, "chunk_index": 0}]
    retrieved = [
        {"text": "noise 1", "metadata": {"source_id": str(uuid4()), "page": 1, "chunk_index": 0}},
        {"text": "noise 2", "metadata": {"source_id": str(uuid4()), "page": 1, "chunk_index": 0}},
        {"text": "match", "metadata": {"source_id": s_id, "page": 1, "chunk_index": 0}},
    ]

    res = evaluate_question_retrieval(expected, retrieved, k=3)

    assert res["hit"] == 1.0
    assert pytest.approx(res["reciprocal_rank"], 0.001) == 1 / 3
    assert res["first_relevant_rank"] == 3


def test_multiple_expected_chunks_partial_recall():
    """When only 1 of 2 expected chunks is retrieved in top K."""
    s_id = str(uuid4())
    n_id = str(uuid4())
    expected = [
        {"source_id": s_id, "page": 1, "chunk_index": 0},
        {"note_id": n_id, "chunk_index": 0},
    ]
    retrieved = [
        {"text": "source match", "metadata": {"source_id": s_id, "page": 1, "chunk_index": 0}},
        {"text": "distractor", "metadata": {"source_id": str(uuid4()), "page": 1, "chunk_index": 0}},
        {"text": "distractor2", "metadata": {"source_id": str(uuid4()), "page": 2, "chunk_index": 1}},
    ]

    res = evaluate_question_retrieval(expected, retrieved, k=3)

    assert res["hit"] == 1.0
    assert res["recall"] == 1 / 2  # 1 out of 2 expected
    assert res["precision"] == 1 / 3  # 1 relevant out of k=3
    assert res["reciprocal_rank"] == 1.0  # first relevant at rank 1


def test_fewer_than_k_results():
    """When the vector store returns fewer results than K."""
    s_id = str(uuid4())
    expected = [{"source_id": s_id, "page": 1, "chunk_index": 0}]
    retrieved = [
        {"text": "only chunk", "metadata": {"source_id": s_id, "page": 1, "chunk_index": 0}}
    ]

    res = evaluate_question_retrieval(expected, retrieved, k=5)

    assert res["hit"] == 1.0
    assert res["recall"] == 1.0
    assert res["precision"] == 1 / 5  # relevant count / K
    assert res["retrieved_count"] == 1


def test_unanswerable_question_exclusion():
    """Questions marked answerable=False must be excluded from retrieval metric aggregations."""
    eval_results = [
        {"k": 3, "hit": 1.0, "recall": 1.0, "precision": 1 / 3, "reciprocal_rank": 1.0},
        {"k": 3, "hit": 0.0, "recall": 0.0, "precision": 0.0, "reciprocal_rank": 0.0},
    ]
    agg = aggregate_retrieval_metrics(eval_results, k=3)

    assert agg["question_count"] == 2
    assert agg["hit_rate"] == 0.5
    assert agg["recall"] == 0.5
    assert agg["precision"] == 0.5 * (1 / 3)
    assert agg["mrr"] == 0.5


def test_full_retrieval_evaluation_on_golden_corpus(eval_corpus_env: EvalEnvironment):
    """End-to-end evaluation run against the golden dataset and pre-populated corpus."""
    results = evaluate_retrieval(eval_corpus_env, k_values=(3, 5))

    assert results["dataset_total"] == 18
    assert results["answerable_count"] == 15
    assert results["unanswerable_count"] == 3

    m3 = results["overall_metrics"][3]
    m5 = results["overall_metrics"][5]

    # Sanity checks on computed metrics
    assert 0.0 <= m3["hit_rate"] <= 1.0
    assert 0.0 <= m3["recall"] <= 1.0
    assert 0.0 <= m3["precision"] <= 1.0
    assert 0.0 <= m3["mrr"] <= 1.0

    assert 0.0 <= m5["hit_rate"] <= 1.0
    assert m5["hit_rate"] >= m3["hit_rate"]  # Hit rate at K=5 must be >= K=3
    assert m5["recall"] >= m3["recall"]      # Recall at K=5 must be >= K=3

    # Unanswerable question reporting
    unans_stats = results["unanswerable_stats"]
    assert unans_stats["total"] == 3
    assert unans_stats["zero_chunks"] + unans_stats["with_chunks"] == 3

    # Formatting verification
    report_text = format_retrieval_report(results)
    assert "RAG RETRIEVAL EVALUATION REPORT" in report_text
    assert "Hit Rate" in report_text
    assert "MRR" in report_text
    assert "q01" in report_text

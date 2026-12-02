"""Deterministic tests for opt-in LLM-as-a-judge evaluation and reporting."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.core.exceptions import LLMTimeoutError
from tests.eval.conftest import EvalEnvironment
from tests.eval.evaluate_groundedness import (
    JudgeEvaluationError,
    build_combined_evaluation_summary,
    evaluate_groundedness,
    evaluate_question_groundedness,
    export_eval_results,
    parse_judge_response,
)
from tests.eval.evaluate_retrieval import evaluate_retrieval


def test_parse_valid_judge_response():
    raw = '{"score": 0.85, "explanation": "Answer is supported by the context."}'
    parsed = parse_judge_response(raw)

    assert parsed["score"] == 0.85
    assert parsed["explanation"] == "Answer is supported by the context."


def test_parse_valid_fenced_json_response():
    raw = '```json\n{"score": 1, "explanation": "Fully grounded."}\n```'
    parsed = parse_judge_response(raw)

    assert parsed["score"] == 1.0
    assert parsed["explanation"] == "Fully grounded."


@pytest.mark.parametrize(
    "bad_raw",
    [
        '{"score": -0.1, "explanation": "Too low"}',
        '{"score": 1.05, "explanation": "Too high"}',
        '{"score": true, "explanation": "Boolean score"}',
        '{"score": "0.8", "explanation": "String score"}',
    ],
)
def test_reject_scores_outside_zero_to_one_or_invalid_type(bad_raw):
    with pytest.raises(JudgeEvaluationError):
        parse_judge_response(bad_raw)


@pytest.mark.parametrize(
    "missing_raw",
    [
        '{"explanation": "No score key"}',
        '{"score": 0.9}',
        '{"score": 0.9, "explanation": "   "}',
        "{}",
    ],
)
def test_reject_missing_required_fields(missing_raw):
    with pytest.raises(JudgeEvaluationError):
        parse_judge_response(missing_raw)


@pytest.mark.parametrize(
    "malformed_raw",
    [
        "",
        "   ",
        "The score is 0.9 because it looks good.",
        '{"score": 0.9, "explanation":',
        '["not", "an", "object"]',
    ],
)
def test_reject_malformed_json(malformed_raw):
    with pytest.raises(JudgeEvaluationError):
        parse_judge_response(malformed_raw)


def test_provider_failure_propagates_cleanly():
    provider = Mock()
    provider.generate.side_effect = LLMTimeoutError("Provider timed out")

    with pytest.raises(LLMTimeoutError, match="timed out"):
        evaluate_question_groundedness(
            llm_provider=provider,
            question_id="q01",
            question="What is MemTable size?",
            answer="128 MB",
            context="Default MemTable size threshold is 128 MB.",
            provider_name="mock",
            model_name="mock-model",
        )


def test_judge_execution_disabled_by_default(eval_env: EvalEnvironment):
    """evaluate_groundedness must refuse execution unless run_judge=True is explicit."""
    provider = Mock()

    with pytest.raises(RuntimeError, match="disabled by default"):
        evaluate_groundedness(eval_env, llm_provider=provider)

    provider.generate.assert_not_called()


def test_pytest_ini_excludes_eval_judge_marker_by_default():
    ini_path = Path(__file__).resolve().parents[2] / "pytest.ini"
    content = ini_path.read_text(encoding="utf-8")

    assert "eval_judge" in content
    assert '-m "not eval_judge"' in content


def test_mocked_groundedness_evaluation_and_json_export(
    eval_corpus_env: EvalEnvironment,
    tmp_path: Path,
):
    """End-to-end groundedness flow with mocked LLM provider and JSON export."""
    mock_provider = Mock()
    mock_provider.model = "mock-judge-v1"

    def fake_generate(*, system_prompt: str, **_kwargs) -> str:
        if "FAITHFULNESS" in system_prompt:
            return '{"score": 0.95, "explanation": "All claims match context."}'
        if "ANSWER RELEVANCE" in system_prompt:
            return '{"score": 0.90, "explanation": "Directly answers question."}'
        if "CONTEXT PRECISION" in system_prompt:
            return '{"score": 0.85, "explanation": "Top chunks are relevant."}'
        return "The default MemTable threshold is 128 MB."

    mock_provider.generate.side_effect = fake_generate

    mini_dataset = {
        "questions": [
            {
                "question_id": "q01",
                "category": "direct_factual",
                "notebook_key": "eval_notebook",
                "question": "What is the default MemTable threshold in NebulaDB?",
                "expected_chunks": [
                    {"source_key": "nebuladb_architecture", "page": 1, "chunk_index": 1}
                ],
                "answerable": True,
            }
        ]
    }

    results = evaluate_groundedness(
        eval_corpus_env,
        llm_provider=mock_provider,
        run_judge=True,
        dataset=mini_dataset,
    )

    assert results["evaluated_count"] == 1
    assert results["model"] == "mock-judge-v1"
    assert results["citation_failures"] == 0
    assert results["averages"]["faithfulness"] == 0.95
    assert results["averages"]["answer_relevance"] == 0.90
    assert results["averages"]["context_precision"] == 0.85

    record = results["records"][0]
    for field in (
        "question_id",
        "question",
        "answer",
        "context",
        "faithfulness",
        "answer_relevance",
        "context_precision",
        "provider",
        "model",
        "evaluated_at",
    ):
        assert field in record

    export_file = export_eval_results(results, tmp_path / "judge_results.json")
    loaded = json.loads(export_file.read_text(encoding="utf-8"))
    assert loaded["evaluated_count"] == 1
    assert loaded["records"][0]["question_id"] == "q01"

    retrieval_res = evaluate_retrieval(eval_corpus_env, dataset=mini_dataset)
    summary = build_combined_evaluation_summary(
        retrieval_results=retrieval_res,
        citation_summary={"passed": 1, "total": 1, "inline_supported": False},
        abstention_summary={"fallback_verified": True},
        groundedness_results=results,
    )
    assert "PART 1: DETERMINISTIC METRICS" in summary
    assert "PART 2: OPT-IN LLM-AS-A-JUDGE METRICS" in summary
    assert "Faithfulness       : 0.9500" in summary

    summary_without_judge = build_combined_evaluation_summary(
        retrieval_results=retrieval_res,
        citation_summary={"passed": 1, "total": 1, "inline_supported": False},
        abstention_summary={"fallback_verified": True},
        groundedness_results=None,
    )
    assert "Not executed (opt-in only" in summary_without_judge


def test_groundedness_records_partial_failures_without_inventing_scores(
    eval_corpus_env: EvalEnvironment,
):
    """Per-question failures are recorded in failures/records without fabricating scores."""
    from tests.eval.evaluate_groundedness import build_markdown_evaluation_report

    mock_provider = Mock()
    mock_provider.model = "mock-judge-v1"
    call_idx = {"n": 0}

    def flaky_generate(*, system_prompt: str, **_kwargs) -> str:
        call_idx["n"] += 1
        # Fail on the second question's chat generation (call 5 after 4 calls for q01)
        if call_idx["n"] == 5:
            raise LLMTimeoutError("Simulated timeout on q02")
        if "FAITHFULNESS" in system_prompt:
            return '{"score": 0.9, "explanation": "Grounded."}'
        if "ANSWER RELEVANCE" in system_prompt:
            return '{"score": 0.8, "explanation": "Relevant."}'
        if "CONTEXT PRECISION" in system_prompt:
            return '{"score": 0.7, "explanation": "Precise."}'
        return "Default MemTable threshold is 128 MB."

    mock_provider.generate.side_effect = flaky_generate

    results = evaluate_groundedness(
        eval_corpus_env,
        llm_provider=mock_provider,
        run_judge=True,
        limit=2,
    )

    assert results["attempted_count"] == 2
    assert results["evaluated_count"] == 1
    assert results["failed_count"] == 1
    assert len(results["failures"]) == 1
    assert results["failures"][0]["error_type"] == "LLMTimeoutError"
    assert results["averages"]["faithfulness"] == 0.9

    md = build_markdown_evaluation_report(
        {
            "generated_at": "2026-12-02T00:00:00+00:00",
            "dataset": {
                "version": "1.0",
                "total_questions": 2,
                "answerable_count": 2,
                "unanswerable_count": 0,
            },
            "configuration": {
                "k_values": [3, 5],
                "judge_top_k": 5,
                "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
                "vector_size": 384,
                "chunk_size": 800,
                "chunk_overlap": 150,
                "context_max_tokens": 2500,
                "max_history_messages": 6,
            },
            "retrieval": {
                "overall_metrics": {3: {}, 5: {}},
                "unanswerable_stats": {"total": 0, "zero_chunks": 0, "with_chunks": 0},
            },
            "citations": {"passed": 2, "total": 2, "inline_supported": False},
            "abstention": {"fallback_verified": True},
            "groundedness": results,
        }
    )
    assert "Judge Failures" in md
    assert "LLMTimeoutError" in md


@pytest.mark.eval_judge
def test_live_opt_in_llm_judge_evaluation(eval_corpus_env: EvalEnvironment):
    """Opt-in live LLM judge run; excluded from normal pytest via pytest.ini."""
    results = evaluate_groundedness(eval_corpus_env, run_judge=True)
    assert results["evaluated_count"] > 0
    assert 0.0 <= results["averages"]["faithfulness"] <= 1.0
    assert 0.0 <= results["averages"]["answer_relevance"] <= 1.0
    assert 0.0 <= results["averages"]["context_precision"] <= 1.0

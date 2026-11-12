"""Opt-in LLM-as-a-judge evaluation and combined Day 17 summary report.

IMPORTANT:
- Judge execution is strictly opt-in (`run_judge=True` / `--run-judge` / `@pytest.mark.eval_judge`).
- Normal pytest runs exclude `@pytest.mark.eval_judge` via `backend/pytest.ini`.
"""

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.llm.base import BaseLLMProvider
from app.llm.factory import get_llm_provider
from app.rag.context_builder import ContextBuilder
from app.services.chat_service import ChatService
from tests.eval.citation_validator import validate_citations
from tests.eval.conftest import EvalEnvironment, load_eval_dataset
from tests.eval.evaluate_retrieval import evaluate_retrieval


class JudgeEvaluationError(ValueError):
    """Raised when an LLM judge response is malformed or fails validation."""


# ---------------------------------------------------------------------------
# Separate Judge Prompts (strictly isolated from application ChatService prompts)
# ---------------------------------------------------------------------------

FAITHFULNESS_SYSTEM_PROMPT = (
    "You are an impartial RAG evaluator assessing FAITHFULNESS.\n"
    "Determine whether every factual claim in the generated answer is supported "
    "by the retrieved context.\n"
    "Return ONLY valid JSON matching: "
    '{"score": <float between 0.0 and 1.0>, "explanation": "<short reason>"}'
)

FAITHFULNESS_USER_PROMPT = (
    "Retrieved Context:\n{context}\n\n"
    "Generated Answer:\n{answer}\n\n"
    "Score faithfulness from 0.0 (unsupported/hallucinated) to 1.0 (fully grounded in context)."
)

ANSWER_RELEVANCE_SYSTEM_PROMPT = (
    "You are an impartial RAG evaluator assessing ANSWER RELEVANCE.\n"
    "Determine how directly and completely the generated answer addresses the user's question.\n"
    "Return ONLY valid JSON matching: "
    '{"score": <float between 0.0 and 1.0>, "explanation": "<short reason>"}'
)

ANSWER_RELEVANCE_USER_PROMPT = (
    "Question:\n{question}\n\n"
    "Generated Answer:\n{answer}\n\n"
    "Score answer relevance from 0.0 (off-topic/unhelpful) to 1.0 (directly answers question)."
)

CONTEXT_PRECISION_SYSTEM_PROMPT = (
    "You are an impartial RAG evaluator assessing CONTEXT PRECISION.\n"
    "Determine whether the retrieved context chunks are relevant and useful for answering the question.\n"
    "Return ONLY valid JSON matching: "
    '{"score": <float between 0.0 and 1.0>, "explanation": "<short reason>"}'
)

CONTEXT_PRECISION_USER_PROMPT = (
    "Question:\n{question}\n\n"
    "Retrieved Context:\n{context}\n\n"
    "Score context precision from 0.0 (irrelevant noise) to 1.0 (highly relevant chunks)."
)


def parse_judge_response(raw_response: str) -> dict[str, Any]:
    """Parse and strictly validate structured JSON output from the LLM judge."""
    if not isinstance(raw_response, str) or not raw_response.strip():
        raise JudgeEvaluationError("Judge returned an empty response.")

    cleaned = raw_response.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise JudgeEvaluationError(f"Malformed JSON from judge: {exc}") from exc

    if not isinstance(data, dict):
        raise JudgeEvaluationError("Judge response JSON must be an object.")

    if "score" not in data:
        raise JudgeEvaluationError("Judge response missing required 'score' field.")
    if "explanation" not in data:
        raise JudgeEvaluationError("Judge response missing required 'explanation' field.")

    raw_score = data["score"]
    if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
        raise JudgeEvaluationError(f"Invalid score type: {type(raw_score).__name__}")

    score = float(raw_score)
    if not math.isfinite(score) or score < 0.0 or score > 1.0:
        raise JudgeEvaluationError(f"Judge score out of [0.0, 1.0] range: {score}")

    explanation = data["explanation"]
    if not isinstance(explanation, str) or not explanation.strip():
        raise JudgeEvaluationError("Judge 'explanation' must be a non-empty string.")

    return {
        "score": score,
        "explanation": explanation.strip(),
    }


def evaluate_dimension(
    llm_provider: BaseLLMProvider,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any]:
    """Invoke the LLM provider for one evaluation dimension and validate output."""
    raw = llm_provider.generate(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.0,
        max_tokens=300,
    )
    return parse_judge_response(raw)


def evaluate_question_groundedness(
    *,
    llm_provider: BaseLLMProvider,
    question_id: str,
    question: str,
    answer: str,
    context: str,
    provider_name: str,
    model_name: str,
) -> dict[str, Any]:
    """Evaluate Faithfulness, Answer Relevance, and Context Precision for one QA item."""
    faithfulness = evaluate_dimension(
        llm_provider,
        FAITHFULNESS_SYSTEM_PROMPT,
        FAITHFULNESS_USER_PROMPT.format(context=context, answer=answer),
    )
    answer_relevance = evaluate_dimension(
        llm_provider,
        ANSWER_RELEVANCE_SYSTEM_PROMPT,
        ANSWER_RELEVANCE_USER_PROMPT.format(question=question, answer=answer),
    )
    context_precision = evaluate_dimension(
        llm_provider,
        CONTEXT_PRECISION_SYSTEM_PROMPT,
        CONTEXT_PRECISION_USER_PROMPT.format(question=question, context=context),
    )

    return {
        "question_id": question_id,
        "question": question,
        "answer": answer,
        "context": context,
        "faithfulness": faithfulness,
        "answer_relevance": answer_relevance,
        "context_precision": context_precision,
        "provider": provider_name,
        "model": model_name,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
    }


class _FixedRetriever:
    """Pass pre-retrieved chunks into ChatService without redundant vector queries."""

    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self._chunks = chunks

    def retrieve(self, **_kwargs) -> list[dict[str, Any]]:
        return self._chunks


def evaluate_groundedness(
    eval_env: EvalEnvironment,
    *,
    llm_provider: BaseLLMProvider | None = None,
    run_judge: bool = False,
    dataset: dict[str, Any] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Run opt-in LLM-as-a-judge evaluation on answerable golden dataset questions."""
    if not run_judge:
        raise RuntimeError(
            "LLM-as-a-judge is disabled by default. "
            "Pass run_judge=True or --run-judge to execute."
        )

    provider = llm_provider or get_llm_provider()
    provider_name = settings.LLM_PROVIDER
    model_name = getattr(provider, "model", settings.LLM_MODEL or "unknown")

    if dataset is None:
        dataset = load_eval_dataset()

    answerable = [q for q in dataset["questions"] if q.get("answerable", True)]
    context_builder = ContextBuilder()
    records: list[dict[str, Any]] = []
    citation_failures = 0

    for q in answerable:
        chunks = eval_env.retriever.retrieve(
            query=q["question"],
            user_id=eval_env.user_id,
            notebook_id=eval_env.notebook_id,
            top_k=top_k,
        )
        context = context_builder.build_context(chunks)

        chat_service = ChatService(
            retriever=_FixedRetriever(chunks),
            context_builder=context_builder,
            llm_provider=provider,
        )
        chat_result = chat_service.answer(
            question=q["question"],
            user_id=eval_env.user_id,
            notebook_id=eval_env.notebook_id,
            top_k=top_k,
        )

        citation_check = validate_citations(chat_result["sources"], chunks)
        if not citation_check["is_valid"]:
            citation_failures += 1

        record = evaluate_question_groundedness(
            llm_provider=provider,
            question_id=q["question_id"],
            question=q["question"],
            answer=chat_result["answer"],
            context=context,
            provider_name=provider_name,
            model_name=model_name,
        )
        record["citation_valid"] = citation_check["is_valid"]
        records.append(record)

    n = len(records)
    averages = {
        "faithfulness": sum(r["faithfulness"]["score"] for r in records) / n if n else 0.0,
        "answer_relevance": sum(r["answer_relevance"]["score"] for r in records) / n if n else 0.0,
        "context_precision": sum(r["context_precision"]["score"] for r in records) / n if n else 0.0,
    }

    return {
        "evaluated_count": n,
        "provider": provider_name,
        "model": model_name,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "averages": averages,
        "citation_failures": citation_failures,
        "records": records,
    }


def export_eval_results(results: dict[str, Any], output_path: Path | str) -> Path:
    """Export evaluation results dictionary to a JSON file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return path


def build_combined_evaluation_summary(
    *,
    retrieval_results: dict[str, Any],
    citation_summary: dict[str, Any],
    abstention_summary: dict[str, Any],
    groundedness_results: dict[str, Any] | None = None,
) -> str:
    """Build combined Day 17 summary separating deterministic and LLM-judge metrics."""
    m3 = retrieval_results["overall_metrics"].get(3, {})
    m5 = retrieval_results["overall_metrics"].get(5, {})
    unans = retrieval_results["unanswerable_stats"]

    lines = [
        "=" * 80,
        "              DAY 17 COMBINED RAG EVALUATION SUMMARY",
        "=" * 80,
        "",
        "PART 1: DETERMINISTIC METRICS (Offline, Reproducible, Zero LLM Cost)",
        "-" * 80,
        f"  Retrieval @ K=3 : Hit Rate={m3.get('hit_rate', 0.0)*100:.2f}% | "
        f"Recall={m3.get('recall', 0.0)*100:.2f}% | "
        f"Precision={m3.get('precision', 0.0)*100:.2f}% | "
        f"MRR={m3.get('mrr', 0.0):.4f}",
        f"  Retrieval @ K=5 : Hit Rate={m5.get('hit_rate', 0.0)*100:.2f}% | "
        f"Recall={m5.get('recall', 0.0)*100:.2f}% | "
        f"Precision={m5.get('precision', 0.0)*100:.2f}% | "
        f"MRR={m5.get('mrr', 0.0):.4f}",
        f"  Unanswerable    : total={unans['total']}, zero_chunks={unans['zero_chunks']}, "
        f"with_chunks={unans['with_chunks']}",
        f"  Citation Checks : passed={citation_summary.get('passed', 0)}/"
        f"{citation_summary.get('total', 0)} "
        f"(inline_validation_supported={citation_summary.get('inline_supported', False)})",
        f"  Abstention      : fallback_verified={abstention_summary.get('fallback_verified', False)}",
        "",
        "PART 2: OPT-IN LLM-AS-A-JUDGE METRICS (Non-CI, External LLM Required)",
        "-" * 80,
    ]

    if groundedness_results is None:
        lines.append("  Status: Not executed (opt-in only; run with --run-judge or -m eval_judge).")
    else:
        avg = groundedness_results["averages"]
        lines.extend([
            f"  Provider / Model   : {groundedness_results['provider']} / {groundedness_results['model']}",
            f"  Evaluated Items    : {groundedness_results['evaluated_count']}",
            f"  Faithfulness       : {avg['faithfulness']:.4f}",
            f"  Answer Relevance   : {avg['answer_relevance']:.4f}",
            f"  Context Precision  : {avg['context_precision']:.4f}",
        ])

    lines.extend([
        "",
        "KNOWN LIMITATIONS",
        "-" * 80,
        "  - Current no-context fallback is deterministic only on empty chunks/empty context.",
        "  - Irrelevant but non-empty retrieved chunks still reach the LLM.",
        "  - Prompt-based abstention is not guaranteed across all queries/models.",
        "  - No similarity threshold should be introduced without separate calibration.",
        "=" * 80,
    ])
    return "\n".join(lines)


def main() -> None:
    """CLI entry point requiring explicit --run-judge for LLM evaluation."""
    parser = argparse.ArgumentParser(description="Day 17 RAG Evaluation CLI")
    parser.add_argument(
        "--run-judge",
        action="store_true",
        help="Opt-in flag to invoke the configured LLM provider as judge.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Optional path to export JSON evaluation results.",
    )
    args = parser.parse_args()

    from uuid import uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.database import Base
    from app.core.security import get_password_hash
    from app.models.conversation import Conversation  # noqa: F401
    from app.models.message import Message  # noqa: F401
    from app.models.notebooks import Notebook  # noqa: F401
    from app.models.note import Note  # noqa: F401
    from app.models.source import Source  # noqa: F401
    from app.models.user import User
    from app.rag.chunker import DocumentChunker
    from app.rag.document_processor import DocumentProcessor
    from app.rag.embedding_service import EmbeddingService
    from app.rag.retriever import Retriever
    from app.rag.vector_store import VectorStore
    from app.repo.notebook_repo import NotebookRepository
    from app.schemas.notebook import NotebookCreate
    from tests.eval.corpus import populate_eval_corpus

    db_url = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    engine = create_engine(db_url)
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    collection_name = f"eval_cli_judge_{uuid4().hex}"
    vector_store = VectorStore(
        url=settings.QDRANT_URL,
        collection_name=collection_name,
        vector_size=EmbeddingService.VECTOR_SIZE,
    )
    vector_store.ensure_collection()

    user = User(
        id=uuid4(),
        email=f"eval_judge_{uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("cli_pass"),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    notebook = NotebookRepository.create(
        db=db,
        user_id=user.id,
        notebook_in=NotebookCreate(title="CLI Evaluation Notebook"),
    )

    embedding_service = EmbeddingService()
    retriever = Retriever(embedding_service=embedding_service, vector_store=vector_store)
    eval_env = EvalEnvironment(
        user=user,
        notebook=notebook,
        vector_store=vector_store,
        retriever=retriever,
        embedding_service=embedding_service,
        document_processor=DocumentProcessor(),
        document_chunker=DocumentChunker(),
        db=db,
    )

    try:
        populate_eval_corpus(eval_env)
        retrieval_results = evaluate_retrieval(eval_env)

        # Deterministic citation sanity check across retrieved chunks per answerable question
        dataset = load_eval_dataset()
        answerable = [q for q in dataset["questions"] if q.get("answerable", True)]
        citation_passed = 0
        for q in answerable:
            chunks = eval_env.retriever.retrieve(
                query=q["question"],
                user_id=eval_env.user_id,
                notebook_id=eval_env.notebook_id,
                top_k=5,
            )
            fake_llm = type("StubLLM", (), {"generate": lambda *_a, **_kw: "Grounded answer."})()
            res = ChatService(
                retriever=_FixedRetriever(chunks),
                context_builder=ContextBuilder(),
                llm_provider=fake_llm,
            ).answer(
                question=q["question"],
                user_id=eval_env.user_id,
                notebook_id=eval_env.notebook_id,
            )
            if validate_citations(res["sources"], chunks)["is_valid"]:
                citation_passed += 1

        citation_summary = {
            "passed": citation_passed,
            "total": len(answerable),
            "inline_supported": False,
        }

        empty_llm = type("FailIfCalled", (), {"generate": lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("LLM called"))})()
        empty_res = ChatService(
            retriever=_FixedRetriever([]),
            context_builder=ContextBuilder(),
            llm_provider=empty_llm,
        ).answer(
            question="Unanswerable check",
            user_id=eval_env.user_id,
            notebook_id=eval_env.notebook_id,
        )
        abstention_summary = {
            "fallback_verified": empty_res["sources"] == [] and "couldn't find" in empty_res["answer"],
        }

        groundedness_results = None
        if args.run_judge:
            groundedness_results = evaluate_groundedness(
                eval_env,
                run_judge=True,
                dataset=dataset,
            )

        print(
            build_combined_evaluation_summary(
                retrieval_results=retrieval_results,
                citation_summary=citation_summary,
                abstention_summary=abstention_summary,
                groundedness_results=groundedness_results,
            )
        )

        if args.output:
            export_payload = {
                "retrieval": retrieval_results,
                "citations": citation_summary,
                "abstention": abstention_summary,
                "groundedness": groundedness_results,
            }
            export_path = export_eval_results(export_payload, args.output)
            print(f"Exported evaluation report to {export_path}")
    finally:
        try:
            vector_store.client.delete_collection(collection_name)
        except Exception:
            pass
        vector_store.close()
        try:
            u = db.get(User, user.id)
            if u:
                db.delete(u)
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()


if __name__ == "__main__":
    main()

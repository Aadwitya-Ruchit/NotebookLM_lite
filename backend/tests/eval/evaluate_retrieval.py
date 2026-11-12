"""Deterministic retrieval evaluation for Day 17 RAG evaluation suite.

Calculates Hit Rate@K, Recall@K, Precision@K, and MRR@K against the
golden evaluation dataset using stable composite chunk metadata.
"""

from typing import Any
from uuid import UUID

from tests.eval.conftest import (
    EvalEnvironment,
    load_eval_dataset,
    map_dataset_to_fixture_ids,
)


def get_chunk_identity(metadata: dict[str, Any]) -> tuple | None:
    """Extract deterministic identity tuple from retrieved chunk metadata."""
    content_type = metadata.get("content_type", "source")

    if content_type == "source" or "source_id" in metadata:
        source_id = metadata.get("source_id")
        page = metadata.get("page")
        chunk_index = metadata.get("chunk_index")
        if source_id is not None and page is not None and chunk_index is not None:
            return ("source", str(source_id), int(page), int(chunk_index))

    elif content_type == "note" or "note_id" in metadata:
        note_id = metadata.get("note_id")
        chunk_index = metadata.get("chunk_index")
        if note_id is not None and chunk_index is not None:
            return ("note", str(note_id), int(chunk_index))

    return None


def get_expected_chunk_identity(expected_chunk: dict[str, Any]) -> tuple | None:
    """Extract deterministic identity tuple from an expected chunk definition."""
    if "source_id" in expected_chunk:
        return (
            "source",
            str(expected_chunk["source_id"]),
            int(expected_chunk["page"]),
            int(expected_chunk["chunk_index"]),
        )
    elif "note_id" in expected_chunk:
        return (
            "note",
            str(expected_chunk["note_id"]),
            int(expected_chunk["chunk_index"]),
        )
    return None


def evaluate_question_retrieval(
    expected_chunks: list[dict[str, Any]],
    retrieved_chunks: list[dict[str, Any]],
    k: int,
) -> dict[str, Any]:
    """Calculate retrieval metrics for a single question at rank cutoff K."""
    if k <= 0:
        raise ValueError("K must be greater than zero.")

    expected_identities = {
        ident
        for chunk in expected_chunks
        if (ident := get_expected_chunk_identity(chunk)) is not None
    }

    if not expected_identities:
        return {
            "k": k,
            "hit": 0.0,
            "recall": 0.0,
            "precision": 0.0,
            "reciprocal_rank": 0.0,
            "first_relevant_rank": None,
            "expected_count": 0,
            "retrieved_count": len(retrieved_chunks[:k]),
            "relevant_count": 0,
        }

    top_k_chunks = retrieved_chunks[:k]
    relevant_retrieved: set[tuple] = set()
    first_relevant_rank: int | None = None

    for rank_idx, chunk in enumerate(top_k_chunks, start=1):
        ident = get_chunk_identity(chunk.get("metadata", {}))
        if ident is not None and ident in expected_identities:
            relevant_retrieved.add(ident)
            if first_relevant_rank is None:
                first_relevant_rank = rank_idx

    hit = 1.0 if len(relevant_retrieved) > 0 else 0.0
    recall = len(relevant_retrieved) / len(expected_identities)
    precision = len(relevant_retrieved) / k
    reciprocal_rank = (1.0 / first_relevant_rank) if first_relevant_rank is not None else 0.0

    return {
        "k": k,
        "hit": hit,
        "recall": recall,
        "precision": precision,
        "reciprocal_rank": reciprocal_rank,
        "first_relevant_rank": first_relevant_rank,
        "expected_count": len(expected_identities),
        "retrieved_count": len(top_k_chunks),
        "relevant_count": len(relevant_retrieved),
    }


def aggregate_retrieval_metrics(
    eval_results: list[dict[str, Any]],
    k: int,
) -> dict[str, float]:
    """Aggregate per-question metrics for cutoff K."""
    matching = [r for r in eval_results if r["k"] == k]
    if not matching:
        return {
            "hit_rate": 0.0,
            "recall": 0.0,
            "precision": 0.0,
            "mrr": 0.0,
            "question_count": 0,
        }

    n = len(matching)
    return {
        "hit_rate": sum(r["hit"] for r in matching) / n,
        "recall": sum(r["recall"] for r in matching) / n,
        "precision": sum(r["precision"] for r in matching) / n,
        "mrr": sum(r["reciprocal_rank"] for r in matching) / n,
        "question_count": n,
    }


def evaluate_retrieval(
    eval_env: EvalEnvironment,
    dataset: dict[str, Any] | None = None,
    k_values: tuple[int, ...] = (3, 5),
) -> dict[str, Any]:
    """Execute retrieval evaluation on the dataset and compute all metrics."""
    if dataset is None:
        dataset = load_eval_dataset()

    mapped_questions = map_dataset_to_fixture_ids(dataset, eval_env)

    answerable_questions = [q for q in mapped_questions if q.get("answerable", True)]
    unanswerable_questions = [q for q in mapped_questions if not q.get("answerable", True)]

    max_k = max(k_values)
    per_question_results: dict[str, dict[str, Any]] = {}

    for question_data in answerable_questions:
        q_id = question_data["question_id"]
        query_text = question_data["question"]
        expected = question_data.get("expected_chunks", [])

        retrieved_chunks = eval_env.retriever.retrieve(
            query=query_text,
            user_id=eval_env.user_id,
            notebook_id=eval_env.notebook_id,
            top_k=max_k,
        )

        q_metrics: dict[int, dict[str, Any]] = {}
        for k in k_values:
            q_metrics[k] = evaluate_question_retrieval(
                expected_chunks=expected,
                retrieved_chunks=retrieved_chunks,
                k=k,
            )

        per_question_results[q_id] = {
            "question_id": q_id,
            "category": question_data.get("category", ""),
            "question": query_text,
            "metrics": q_metrics,
            "retrieved_count": len(retrieved_chunks),
        }

    unanswerable_stats = {
        "total": len(unanswerable_questions),
        "zero_chunks": 0,
        "with_chunks": 0,
    }

    for unans in unanswerable_questions:
        retrieved_chunks = eval_env.retriever.retrieve(
            query=unans["question"],
            user_id=eval_env.user_id,
            notebook_id=eval_env.notebook_id,
            top_k=max_k,
        )
        if len(retrieved_chunks) == 0:
            unanswerable_stats["zero_chunks"] += 1
        else:
            unanswerable_stats["with_chunks"] += 1

    overall_metrics: dict[int, dict[str, float]] = {}
    for k in k_values:
        evals_at_k = [q["metrics"][k] for q in per_question_results.values()]
        overall_metrics[k] = aggregate_retrieval_metrics(evals_at_k, k)

    return {
        "dataset_total": len(mapped_questions),
        "answerable_count": len(answerable_questions),
        "unanswerable_count": len(unanswerable_questions),
        "overall_metrics": overall_metrics,
        "unanswerable_stats": unanswerable_stats,
        "per_question_results": per_question_results,
    }


def format_retrieval_report(results: dict[str, Any]) -> str:
    """Format evaluation results into a human-readable terminal report."""
    lines: list[str] = [
        "=" * 80,
        "                 RAG RETRIEVAL EVALUATION REPORT (DAY 17)",
        "=" * 80,
        f"Dataset Summary:",
        f"  Total Questions:        {results['dataset_total']}",
        f"  Answerable Questions:   {results['answerable_count']}",
        f"  Unanswerable Questions: {results['unanswerable_count']}",
        "",
        "-" * 80,
        "Overall Retrieval Metrics (Answerable Questions Only):",
        "-" * 80,
        f"  {'Metric':<20} {'@ K=3':<15} {'@ K=5':<15}",
        f"  {'-'*50}",
    ]

    m3 = results["overall_metrics"].get(3, {})
    m5 = results["overall_metrics"].get(5, {})

    lines.extend([
        f"  {'Hit Rate':<20} {m3.get('hit_rate', 0.0) * 100:>6.2f}%         {m5.get('hit_rate', 0.0) * 100:>6.2f}%",
        f"  {'Recall':<20} {m3.get('recall', 0.0) * 100:>6.2f}%         {m5.get('recall', 0.0) * 100:>6.2f}%",
        f"  {'Precision':<20} {m3.get('precision', 0.0) * 100:>6.2f}%         {m5.get('precision', 0.0) * 100:>6.2f}%",
        f"  {'MRR':<20} {m3.get('mrr', 0.0):>7.4f}          {m5.get('mrr', 0.0):>7.4f}",
        "",
        "-" * 80,
        "Unanswerable Questions Analysis (Excluded from metrics):",
        "-" * 80,
        f"  Total Unanswerable:               {results['unanswerable_stats']['total']}",
        f"  Returned 0 chunks (empty):        {results['unanswerable_stats']['zero_chunks']}",
        f"  Returned >=1 chunks:              {results['unanswerable_stats']['with_chunks']}",
        "  Note: Standard vector retrieval returns nearest neighbors by cosine score.",
        "  Groundedness, fallback abstention, and citation checks handle these downstream.",
        "",
        "-" * 80,
        "Per-Question Retrieval Results:",
        "-" * 80,
        f"  {'ID':<5} {'Category':<25} {'K=3 Hit':<9} {'K=3 Rank':<10} {'K=5 Hit':<9} {'K=5 Rank':<10}",
        f"  {'-'*70}",
    ])

    for q_id, q_data in sorted(results["per_question_results"].items()):
        k3 = q_data["metrics"].get(3, {})
        k5 = q_data["metrics"].get(5, {})

        hit_3 = "YES" if k3.get("hit") else "NO"
        rank_3 = f"Rank {k3['first_relevant_rank']}" if k3.get("first_relevant_rank") else "None"

        hit_5 = "YES" if k5.get("hit") else "NO"
        rank_5 = f"Rank {k5['first_relevant_rank']}" if k5.get("first_relevant_rank") else "None"

        lines.append(
            f"  {q_id:<5} {q_data['category']:<25} {hit_3:<9} {rank_3:<10} {hit_5:<9} {rank_5:<10}"
        )

    lines.extend(["=" * 80, ""])
    return "\n".join(lines)


def print_retrieval_report(results: dict[str, Any]) -> None:
    """Print the formatted report to stdout."""
    print(format_retrieval_report(results))


def main() -> None:
    """CLI runner executing standalone retrieval evaluation."""
    from uuid import uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.core.config import settings
    from app.core.database import Base
    from app.core.security import get_password_hash
    from app.models.user import User
    from app.models.notebooks import Notebook
    from app.models.source import Source
    from app.models.note import Note
    from app.models.conversation import Conversation
    from app.models.message import Message
    from app.schemas.notebook import NotebookCreate
    from app.repo.notebook_repo import NotebookRepository
    from app.rag.embedding_service import EmbeddingService
    from app.rag.vector_store import VectorStore
    from app.rag.retriever import Retriever
    from app.rag.document_processor import DocumentProcessor
    from app.rag.chunker import DocumentChunker
    from tests.eval.corpus import populate_eval_corpus

    print("Initializing isolated evaluation environment for CLI benchmark...")

    db_url = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    engine = create_engine(db_url)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    db = session_factory()

    collection_name = f"eval_cli_{uuid4().hex}"
    vector_store = VectorStore(
        url=settings.QDRANT_URL,
        collection_name=collection_name,
        vector_size=EmbeddingService.VECTOR_SIZE,
    )
    vector_store.ensure_collection()

    user = User(
        id=uuid4(),
        email=f"eval_cli_{uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("cli_pass"),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    notebook = NotebookRepository.create(
        db=db,
        user_id=user.id,
        notebook_in=NotebookCreate(
            title="CLI Retrieval Benchmark Notebook",
            description="Ephemeral benchmark notebook",
        ),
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
        results = evaluate_retrieval(eval_env)
        print_retrieval_report(results)
    finally:
        print("Tearing down evaluation resources...")
        try:
            vector_store.client.delete_collection(collection_name)
        except Exception:
            pass
        vector_store.close()

        try:
            user_to_delete = db.get(User, user.id)
            if user_to_delete:
                db.delete(user_to_delete)
                db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()


if __name__ == "__main__":
    main()

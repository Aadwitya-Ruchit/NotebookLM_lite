"""Reproducible HTTP RAG pipeline performance benchmark.

Runs controlled chat requests against an isolated test database and Qdrant
collection, capturing client-side throughput/latency and server-side stage
metrics from MetricsCollector. Uses a deterministic stub LLM by default to
avoid external provider costs unless --live-llm is explicitly specified.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault(
    "TEST_DATABASE_URL",
    "postgresql://rag_user:rag_password@localhost:5432/rag_notebook_test",
)

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.api.routes import chat as chat_route
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.metrics import MetricsCollector, metrics_collector
from app.core.security import get_password_hash
from app.llm.base import BaseLLMProvider
from app.llm.factory import get_llm_provider
from app.main import app
from app.models.conversation import Conversation  # noqa: F401
from app.models.message import Message  # noqa: F401
from app.models.note import Note  # noqa: F401
from app.models.notebooks import Notebook  # noqa: F401
from app.models.source import Source  # noqa: F401
from app.models.user import User
from app.rag.embedding_service import EmbeddingService, get_embedding_service
from app.rag.retriever import Retriever
from app.rag.vector_store import VectorStore
from app.repo.notebook_repo import NotebookRepository
from app.repo.source_repo import create_source
from app.schemas.notebook import NotebookCreate
from app.services.chat_service import ChatService
from tests.eval.corpus import CORPUS_NOTES, CORPUS_SOURCES

BENCHMARK_QUERIES = [
    "What is the default MemTable size threshold in NebulaDB before flushing to Level 0 SSTables?",
    "What is the follower heartbeat interval configured in the Starlight Consensus protocol?",
    "What are the guaranteed Recovery Time Objective (RTO) and Recovery Point Objective (RPO) during disaster recovery?",
    "What are the four role tiers in NebulaDB's role-based access control system?",
    "What network port is designated for internal cluster traffic and what dedicated NVMe disk size is required per node?",
]


class _StubLLMProvider(BaseLLMProvider):
    """Deterministic zero-cost LLM stub for offline pipeline benchmarking."""

    model = "stub-deterministic-v1"

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1000,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        return "Benchmark grounded response from retrieved notebook context."


def _build_session_factory():
    db_url = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    if not db_url:
        raise RuntimeError("TEST_DATABASE_URL or DATABASE_URL must be configured.")
    engine = create_engine(db_url)
    Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _seed_benchmark_corpus(
    db,
    user: User,
    notebook_id,
    embedding_service: EmbeddingService,
    vector_store: VectorStore,
) -> None:
    """Populate isolated Qdrant collection with the NebulaDB evaluation passages."""
    for source_data in CORPUS_SOURCES.values():
        source = create_source(
            db,
            Source(
                notebook_id=notebook_id,
                user_id=user.id,
                filename=source_data["filename"],
                file_path=f"bench_uploads/{source_data['filename']}",
                file_size=1024,
                file_type="pdf",
                status="COMPLETED",
            ),
        )
        texts = [txt for _, txt in source_data["page_chunks"]]
        vectors = embedding_service.embed_texts(texts)
        payloads = [
            {
                "text": txt,
                "source_id": str(source.id),
                "source_type": "pdf",
                "filename": source_data["filename"],
                "page": page,
                "chunk_index": idx,
            }
            for idx, (page, txt) in enumerate(source_data["page_chunks"])
        ]
        vector_store.upsert_chunks(
            vectors=vectors,
            payloads=payloads,
            user_id=user.id,
            notebook_id=notebook_id,
            source_id=source.id,
            content_type="source",
        )

    for note_data in CORPUS_NOTES.values():
        note = Note(
            notebook_id=notebook_id,
            user_id=user.id,
            title=note_data["title"],
            content=note_data["content"],
        )
        db.add(note)
        db.commit()
        db.refresh(note)
        text_body = f"Title: {note.title}\n\n{note.content}".strip()
        vectors = embedding_service.embed_texts([text_body])
        vector_store.upsert_chunks(
            vectors=vectors,
            payloads=[{"text": text_body, "title": note.title, "chunk_index": 0}],
            user_id=user.id,
            notebook_id=notebook_id,
            note_id=note.id,
            content_type="note",
        )


def run_benchmark_scenario(
    *,
    requests_count: int,
    concurrency: int,
    headers: dict[str, str],
    notebook_id: str,
) -> dict[str, Any]:
    """Execute one controlled HTTP chat benchmark scenario."""
    if requests_count <= 0 or concurrency <= 0:
        raise ValueError("requests_count and concurrency must be greater than zero.")

    metrics_collector.reset()
    latencies_ms: list[float] = []
    errors: list[dict[str, Any]] = []

    def execute_one(idx: int) -> tuple[float, dict[str, Any] | None]:
        query = BENCHMARK_QUERIES[idx % len(BENCHMARK_QUERIES)]
        req_id = f"bench-{concurrency}-{idx}-{uuid4().hex[:8]}"
        t0 = time.perf_counter()
        try:
            with TestClient(app) as client:
                resp = client.post(
                    f"/api/v1/notebooks/{notebook_id}/chat",
                    headers={**headers, "X-Request-ID": req_id},
                    json={"message": query},
                )
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            if resp.status_code != 200:
                return elapsed_ms, {
                    "request_index": idx,
                    "status_code": resp.status_code,
                    "error_type": "HTTPStatusError",
                }
            return elapsed_ms, None
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            return elapsed_ms, {
                "request_index": idx,
                "status_code": None,
                "error_type": type(exc).__name__,
            }

    t_wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(execute_one, range(requests_count)))
    wall_duration_s = round(time.perf_counter() - t_wall_start, 4)

    for elapsed_ms, err in results:
        latencies_ms.append(elapsed_ms)
        if err is not None:
            errors.append(err)

    latency_stats = MetricsCollector._calc_stats(latencies_ms)
    error_count = len(errors)
    error_rate = round(error_count / requests_count, 4) if requests_count else 0.0
    throughput_rps = round(requests_count / wall_duration_s, 2) if wall_duration_s > 0 else 0.0

    return {
        "requests": requests_count,
        "concurrency": concurrency,
        "wall_duration_s": wall_duration_s,
        "throughput_rps": throughput_rps,
        "error_count": error_count,
        "error_rate": error_rate,
        "errors": errors[:20],
        "client_latency_ms": latency_stats,
        "server_metrics": metrics_collector.get_summary(),
    }


def build_markdown_performance_report(report: dict[str, Any]) -> str:
    """Format JSON performance report into Markdown."""
    cfg = report["configuration"]
    lines = [
        "# RAG Pipeline Performance Benchmark Report",
        "",
        f"- **Generated At (UTC):** `{report['generated_at']}`",
        f"- **LLM Mode:** `{cfg['llm_mode']}` (`provider={cfg['llm_provider']}`, `model={cfg['llm_model']}`)",
        f"- **Requests per Scenario:** `{cfg['requests']}` | **Concurrencies:** `{cfg['concurrencies']}`",
        f"- **Embedding Model:** `{cfg['embedding_model']}` ({cfg['vector_size']} dims)",
        f"- **Rate Limiting Enabled:** `{cfg['rate_limit_enabled']}`",
        "",
        "## Scenario Summary",
        "",
        "| Concurrency | Requests | Wall Time (s) | Throughput (req/s) | Errors | Error Rate | Client Avg (ms) | Client P50 (ms) | Client P95 (ms) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for sc in report["scenarios"]:
        cl = sc["client_latency_ms"]
        lines.append(
            f"| {sc['concurrency']} | {sc['requests']} | {sc['wall_duration_s']:.3f} | "
            f"{sc['throughput_rps']:.2f} | {sc['error_count']} | {sc['error_rate'] * 100:.2f}% | "
            f"{cl['avg_ms']} | {cl['p50_ms']} | {cl['p95_ms']} |"
        )

    for sc in report["scenarios"]:
        srv = sc["server_metrics"]
        lat = srv["latency_ms"]
        llm = srv["llm_usage"]
        lines.extend([
            "",
            f"## Stage-Level Latency & Usage (Concurrency = {sc['concurrency']})",
            "",
            "| Stage | Count | Avg (ms) | P50 (ms) | P95 (ms) | Min (ms) | Max (ms) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for stage in ("chat_total", "query_embedding", "vector_retrieval", "context_building", "llm_generation"):
            st = lat[stage]
            lines.append(
                f"| {stage} | {st['count']} | {st['avg_ms']} | {st['p50_ms']} | "
                f"{st['p95_ms']} | {st['min_ms']} | {st['max_ms']} |"
            )
        lines.extend([
            "",
            f"- **Token Usage:** prompt={llm['prompt_tokens']}, completion={llm['completion_tokens']}, "
            f"total={llm['total_tokens']}, unavailable_count={llm['usage_unavailable_count']}",
            f"- **LLM Requests / Failures:** total={llm['total_llm_requests']}, failed={llm['failed_llm_requests']}, "
            f"error_categories={llm['error_categories']}",
        ])

    lines.extend(["", "## Limitations", ""])
    for lim in report["limitations"]:
        lines.append(f"- {lim}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG Pipeline Performance Benchmark")
    parser.add_argument("--requests", type=int, default=20, help="Requests per concurrency scenario.")
    parser.add_argument(
        "--concurrencies",
        type=int,
        nargs="+",
        default=[1, 4],
        help="Concurrency levels to benchmark (e.g. 1 4).",
    )
    parser.add_argument(
        "--live-llm",
        action="store_true",
        help="Opt-in: call the configured external LLM provider instead of stub.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/rag_performance_report.json",
        help="Path for JSON performance report.",
    )
    parser.add_argument(
        "--markdown-output",
        type=str,
        default="reports/rag_performance_report.md",
        help="Path for Markdown performance report.",
    )
    args = parser.parse_args()

    engine, SessionLocalTest = _build_session_factory()
    db = SessionLocalTest()
    collection_name = f"bench_chunks_{uuid4().hex}"
    vector_store = VectorStore(
        url=settings.QDRANT_URL,
        collection_name=collection_name,
        vector_size=EmbeddingService.VECTOR_SIZE,
    )
    vector_store.ensure_collection()
    embedding_service = get_embedding_service()

    orig_collection = settings.QDRANT_COLLECTION
    orig_rate_limit = settings.RATE_LIMIT_ENABLED
    orig_chat_service = chat_route.ChatService
    orig_overrides = dict(app.dependency_overrides)

    email = f"bench_{uuid4().hex[:8]}@example.com"
    user = User(
        id=uuid4(),
        email=email,
        hashed_password=get_password_hash("bench_password_123"),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    notebook = NotebookRepository.create(
        db=db,
        user_id=user.id,
        notebook_in=NotebookCreate(title="Benchmark Notebook", description="Performance run"),
    )
    _seed_benchmark_corpus(db, user, notebook.id, embedding_service, vector_store)

    def override_get_db():
        session = SessionLocalTest()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    settings.QDRANT_COLLECTION = collection_name
    settings.RATE_LIMIT_ENABLED = False

    if args.live_llm:
        llm_provider = get_llm_provider()
        llm_mode = "live_provider"
        llm_provider_name = settings.LLM_PROVIDER
        llm_model_name = getattr(llm_provider, "model", settings.LLM_MODEL or "unknown")
    else:
        llm_provider = _StubLLMProvider()
        llm_mode = "mock_stub"
        llm_provider_name = "stub"
        llm_model_name = _StubLLMProvider.model

    def make_chat_service():
        return ChatService(
            retriever=Retriever(
                embedding_service=embedding_service,
                vector_store=VectorStore(url=settings.QDRANT_URL, collection_name=collection_name),
            ),
            llm_provider=llm_provider,
        )

    chat_route.ChatService = make_chat_service

    try:
        with TestClient(app) as auth_client:
            login_res = auth_client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "bench_password_123"},
            )
            if login_res.status_code != 200:
                raise RuntimeError(f"Benchmark login failed: {login_res.status_code}")
            token = login_res.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

        # Warm up one request before measuring so one-time initialization isn't skewed
        with TestClient(app) as warm_client:
            warm_res = warm_client.post(
                f"/api/v1/notebooks/{notebook.id}/chat",
                headers=headers,
                json={"message": BENCHMARK_QUERIES[0]},
            )
            if warm_res.status_code != 200:
                raise RuntimeError(f"Warmup request failed: {warm_res.status_code}")

        scenarios = [
            run_benchmark_scenario(
                requests_count=args.requests,
                concurrency=conc,
                headers=headers,
                notebook_id=str(notebook.id),
            )
            for conc in args.concurrencies
        ]

        limitations = [
            "Requests ran in-process via FastAPI TestClient rather than over external TCP/uvicorn sockets.",
            "Rate limiting was disabled during throughput measurement (RATE_LIMIT_ENABLED=False).",
            "Isolated test PostgreSQL database and ephemeral Qdrant collection (13 seeded chunks) were used.",
        ]
        if llm_mode == "mock_stub":
            limitations.append(
                "LLM generation used a zero-latency deterministic stub (_StubLLMProvider); "
                "llm_generation stage latency and token usage are unavailable/not measured here."
            )

        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "configuration": {
                "requests": args.requests,
                "concurrencies": list(args.concurrencies),
                "llm_mode": llm_mode,
                "llm_provider": llm_provider_name,
                "llm_model": llm_model_name,
                "embedding_model": EmbeddingService.MODEL_NAME,
                "vector_size": EmbeddingService.VECTOR_SIZE,
                "qdrant_collection": collection_name,
                "rate_limit_enabled": settings.RATE_LIMIT_ENABLED,
                "seeded_chunks": 13,
            },
            "scenarios": scenarios,
            "limitations": limitations,
        }

        out_json = Path(args.output)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

        out_md = Path(args.markdown_output)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(build_markdown_performance_report(report), encoding="utf-8")

        print(f"Benchmark complete. JSON: {out_json} | Markdown: {out_md}")
    finally:
        chat_route.ChatService = orig_chat_service
        settings.QDRANT_COLLECTION = orig_collection
        settings.RATE_LIMIT_ENABLED = orig_rate_limit
        app.dependency_overrides = orig_overrides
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
        engine.dispose()


if __name__ == "__main__":
    main()

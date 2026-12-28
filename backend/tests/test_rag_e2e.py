"""HTTP end-to-end verification of the RAG pipeline and tenant isolation."""

from io import BytesIO
from uuid import UUID

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.api.routes import chat as chat_route
from app.api.routes.sources import get_ingestion_task
from app.core.config import settings
from app.llm.base import BaseLLMProvider
from app.main import app
from app.rag.embedding_service import get_embedding_service
from app.rag.retriever import Retriever
from app.rag.vector_store import VectorStore
from app.services import ingestion_task
from app.services.chat_service import ChatService
from app.services.ingestion_task import run_ingestion_task
from tests.conftest import TestingSessionLocal


def _build_pdf_bytes(page_texts: list[str]) -> bytes:
    """Create valid multi-page PDF bytes using installed pypdf + reportlab."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for text in page_texts:
        pdf.drawString(40, 750, text)
        pdf.showPage()
    pdf.save()
    buffer.seek(0)

    writer = PdfWriter()
    writer.append_pages_from_reader(PdfReader(buffer))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _register_and_login(client, email: str) -> str:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def _create_notebook(client, headers: dict[str, str], title: str) -> str:
    res = client.post(
        "/api/v1/notebooks",
        headers=headers,
        json={"title": title, "description": "E2E RAG test"},
    )
    assert res.status_code == 201
    return res.json()["id"]


class _SpyLLMProvider(BaseLLMProvider):
    """Captures prompts/history passed by ChatService without external network calls."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 1000,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "history": history,
            }
        )
        import re

        if (
            "[Source: nebuladb_e2e.pdf | Page: 2]" in user_prompt
            and "[Source: nebuladb_e2e.pdf | Page: 1]" not in user_prompt
        ):
            return (
                "Starlight Consensus runs follower heartbeats every 50 milliseconds. "
                "[Source: nebuladb_e2e.pdf | Page: 2]"
            )
        answer = (
            "NovaTree uses a 128 MB MemTable threshold and production clusters "
            "require 5 nodes. [Source: nebuladb_e2e.pdf | Page: 1]"
        )
        note_match = re.search(r"\[Note: [^\]]+\]", user_prompt)
        if note_match:
            answer = f"{answer} {note_match.group(0)}"
        return answer


def test_http_rag_pipeline_end_to_end_and_isolation(client, monkeypatch):
    """Verify upload -> background ingestion -> note indexing -> chat -> citations -> isolation."""
    app.dependency_overrides[get_ingestion_task] = lambda: run_ingestion_task
    monkeypatch.setattr(ingestion_task, "SessionLocal", TestingSessionLocal)

    spy_llm = _SpyLLMProvider()
    monkeypatch.setattr(
        chat_route,
        "ChatService",
        lambda: ChatService(llm_provider=spy_llm),
    )

    token_a = _register_and_login(client, "e2e_user_a@example.com")
    token_b = _register_and_login(client, "e2e_user_b@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    nb_a1 = _create_notebook(client, headers_a, "User A Primary")
    nb_a2 = _create_notebook(client, headers_a, "User A Empty")

    # 1. Upload valid 2-page PDF -> triggers real background ingestion into Qdrant
    pdf_bytes = _build_pdf_bytes(
        [
            "NebulaDB NovaTree MemTable threshold defaults to 128 MB before flushing SSTables.",
            "Starlight Consensus runs follower heartbeats every 50 milliseconds.",
        ]
    )
    upload_ok = client.post(
        f"/api/v1/notebooks/{nb_a1}/sources",
        headers=headers_a,
        files={"file": ("nebuladb_e2e.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_ok.status_code == 202
    ok_source_id = upload_ok.json()["id"]

    # 2. Upload malformed PDF (%PDF- header, invalid body) -> safe FAILED state, no vectors
    upload_bad = client.post(
        f"/api/v1/notebooks/{nb_a1}/sources",
        headers=headers_a,
        files={"file": ("corrupt.pdf", b"%PDF-1.4\ncorrupt-payload", "application/pdf")},
    )
    assert upload_bad.status_code == 202
    bad_source_id = upload_bad.json()["id"]

    sources_res = client.get(f"/api/v1/notebooks/{nb_a1}/sources", headers=headers_a)
    assert sources_res.status_code == 200
    by_id = {s["id"]: s for s in sources_res.json()}
    assert by_id[ok_source_id]["status"] == "COMPLETED"
    assert by_id[ok_source_id]["error_message"] is None
    assert by_id[bad_source_id]["status"] == "FAILED"
    assert by_id[bad_source_id]["error_message"]

    # 3. Create a note in nb_a1 -> indexed into Qdrant
    note_res = client.post(
        f"/api/v1/notebooks/{nb_a1}/notes",
        headers=headers_a,
        json={
            "title": "Cluster Sizing",
            "content": "Production NebulaDB clusters require a minimum of 5 nodes.",
        },
    )
    assert note_res.status_code == 201
    note_id = note_res.json()["id"]

    # 4. Chat turn 1 -> retrieves both PDF and Note chunks, builds context, returns citations
    chat1 = client.post(
        f"/api/v1/notebooks/{nb_a1}/chat",
        headers=headers_a,
        json={"message": "What is the MemTable threshold and minimum production nodes?"},
    )
    assert chat1.status_code == 200
    c1_data = chat1.json()
    conv_id = c1_data["conversation_id"]
    assert conv_id is not None
    assert len(spy_llm.calls) == 1
    assert "[Source: nebuladb_e2e.pdf | Page: 1]" in spy_llm.calls[0]["user_prompt"]
    assert f"[Note: Cluster Sizing | Note ID: {note_id}]" in spy_llm.calls[0]["user_prompt"]
    assert spy_llm.calls[0]["history"] == []

    source_types = {s["type"] for s in c1_data["sources"]}
    assert "source" in source_types
    assert "note" in source_types

    # 5. Chat turn 2 on same conversation -> conversation history passed to LLM
    chat2 = client.post(
        f"/api/v1/notebooks/{nb_a1}/chat",
        headers=headers_a,
        json={
            "message": "And what is the heartbeat interval?",
            "conversation_id": conv_id,
        },
    )
    assert chat2.status_code == 200
    assert len(spy_llm.calls) == 2
    assert len(spy_llm.calls[1]["history"]) == 2
    assert spy_llm.calls[1]["history"][0]["role"] == "user"
    assert spy_llm.calls[1]["history"][1]["role"] == "assistant"
    assert "[Source: nebuladb_e2e.pdf | Page: 2]" in spy_llm.calls[1]["user_prompt"]

    # 6. Same-user cross-notebook isolation (nb_a2 has no indexed data)
    chat_empty_nb = client.post(
        f"/api/v1/notebooks/{nb_a2}/chat",
        headers=headers_a,
        json={"message": "What is the MemTable threshold?"},
    )
    assert chat_empty_nb.status_code == 200
    assert chat_empty_nb.json()["sources"] == []
    assert "couldn't find relevant information" in chat_empty_nb.json()["answer"]
    assert len(spy_llm.calls) == 2  # LLM not called on empty retrieval

    # 7. Cross-user HTTP & direct Qdrant Retriever isolation
    cross_user_chat = client.post(
        f"/api/v1/notebooks/{nb_a1}/chat",
        headers=headers_b,
        json={"message": "What is the MemTable threshold?"},
    )
    assert cross_user_chat.status_code == 404

    me_b = client.get("/api/v1/auth/me", headers=headers_b)
    assert me_b.status_code == 200
    user_b_id = UUID(me_b.json()["id"])

    direct_retriever = Retriever(
        embedding_service=get_embedding_service(),
        vector_store=VectorStore(
            url=settings.QDRANT_URL,
            collection_name=settings.QDRANT_COLLECTION,
        ),
    )
    assert (
        direct_retriever.retrieve(
            query="MemTable threshold",
            user_id=user_b_id,
            notebook_id=UUID(nb_a1),
            top_k=5,
        )
        == []
    )

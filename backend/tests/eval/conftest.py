"""Shared fixtures for Day 17 RAG evaluation suite.

Provides isolated test collections in Qdrant, evaluation database records,
and unified access through logical fixture keys.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.notebooks import Notebook
from app.models.note import Note
from app.models.source import Source
from app.models.user import User
from app.rag.chunker import DocumentChunker
from app.rag.document_processor import DocumentProcessor
from app.rag.embedding_service import EmbeddingService
from app.rag.retriever import Retriever
from app.rag.vector_store import VectorStore
from app.repo.notebook_repo import NotebookRepository
from app.repo.note_repo import NoteRepository
from app.repo.source_repo import create_source
from app.schemas.notebook import NotebookCreate
from app.services.note_service import NOTE_SPLITTER
from tests.eval.corpus import populate_eval_corpus


@pytest.fixture(scope="session")
def eval_embedding_service() -> EmbeddingService:
    """Load local embedding model once for all evaluation tests."""
    return EmbeddingService()


@pytest.fixture
def eval_collection_name() -> str:
    """Generate a unique Qdrant collection name for evaluation isolation."""
    return f"eval_chunks_{uuid4().hex}"


@pytest.fixture
def eval_vector_store(eval_collection_name: str):
    """Provide an isolated Qdrant vector store and purge it on teardown."""
    store = VectorStore(
        url=settings.QDRANT_URL,
        collection_name=eval_collection_name,
        vector_size=EmbeddingService.VECTOR_SIZE,
    )
    store.ensure_collection()

    yield store

    try:
        store.client.delete_collection(eval_collection_name)
    except Exception:
        pass
    finally:
        store.close()


@pytest.fixture
def eval_retriever(
    eval_embedding_service: EmbeddingService,
    eval_vector_store: VectorStore,
) -> Retriever:
    """Retriever bound to the isolated evaluation VectorStore."""
    return Retriever(
        embedding_service=eval_embedding_service,
        vector_store=eval_vector_store,
    )


@pytest.fixture
def eval_document_processor() -> DocumentProcessor:
    return DocumentProcessor()


@pytest.fixture
def eval_document_chunker() -> DocumentChunker:
    return DocumentChunker()


@pytest.fixture
def eval_user(db: Session):
    """Create an evaluation test user and explicitly remove on teardown."""
    user_id = uuid4()
    user = User(
        id=user_id,
        email=f"eval_{uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("eval_secret"),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    try:
        user_to_delete = db.get(User, user_id)
        if user_to_delete:
            db.delete(user_to_delete)
            db.commit()
    except Exception:
        db.rollback()


@pytest.fixture
def eval_notebook(db: Session, eval_user: User) -> Notebook:
    """Create an evaluation notebook owned by eval_user and clean up after."""
    notebook = NotebookRepository.create(
        db=db,
        user_id=eval_user.id,
        notebook_in=NotebookCreate(
            title="Eval Benchmark Notebook",
            description="Isolated notebook for Day 17 evaluation tests",
        ),
    )

    yield notebook

    try:
        nb_to_delete = db.get(Notebook, notebook.id)
        if nb_to_delete:
            db.delete(nb_to_delete)
            db.commit()
    except Exception:
        db.rollback()


@dataclass
class EvalEnvironment:
    """Stateful container mapping stable logical keys to created records."""

    user: User
    notebook: Notebook
    vector_store: VectorStore
    retriever: Retriever
    embedding_service: EmbeddingService
    document_processor: DocumentProcessor
    document_chunker: DocumentChunker
    db: Session
    source_ids: dict[str, UUID] = field(default_factory=dict)
    note_ids: dict[str, UUID] = field(default_factory=dict)

    @property
    def user_id(self) -> UUID:
        return self.user.id

    @property
    def notebook_id(self) -> UUID:
        return self.notebook.id

    def add_note(self, key: str, title: str, content: str) -> Note:
        """Create a note in DB, index in eval VectorStore, and register logical key."""
        note = NoteRepository.create(
            db=self.db,
            notebook_id=self.notebook_id,
            user_id=self.user_id,
            title=title,
            content=content,
        )
        self.note_ids[key] = note.id

        text = f"Title: {note.title}\n\n{note.content}".strip()
        chunks = NOTE_SPLITTER.split_text(text)
        if chunks:
            vectors = self.embedding_service.embed_texts(chunks)
            payloads = [
                {
                    "text": chunk,
                    "title": note.title,
                    "chunk_index": index,
                }
                for index, chunk in enumerate(chunks)
            ]
            self.vector_store.upsert_chunks(
                vectors=vectors,
                payloads=payloads,
                user_id=self.user_id,
                notebook_id=self.notebook_id,
                note_id=note.id,
                content_type="note",
            )
        return note

    def add_source_chunks(
        self,
        key: str,
        filename: str,
        page_chunks: list[tuple[int, str]],
    ) -> Source:
        """Create a source in DB, index in eval VectorStore, and register logical key."""
        source = Source(
            notebook_id=self.notebook_id,
            user_id=self.user_id,
            filename=filename,
            file_path=f"eval_uploads/{filename}",
            file_size=1024,
            file_type="pdf",
            status="COMPLETED",
        )
        created_source = create_source(self.db, source)
        self.source_ids[key] = created_source.id

        if page_chunks:
            texts = [chunk_text for _, chunk_text in page_chunks]
            vectors = self.embedding_service.embed_texts(texts)
            payloads = [
                {
                    "text": chunk_text,
                    "source_id": str(created_source.id),
                    "source_type": "pdf",
                    "filename": filename,
                    "page": page_number,
                    "chunk_index": index,
                }
                for index, (page_number, chunk_text) in enumerate(page_chunks)
            ]
            self.vector_store.upsert_chunks(
                vectors=vectors,
                payloads=payloads,
                user_id=self.user_id,
                notebook_id=self.notebook_id,
                source_id=created_source.id,
                content_type="source",
            )
        return created_source


@pytest.fixture
def eval_env(
    db: Session,
    eval_user: User,
    eval_notebook: Notebook,
    eval_vector_store: VectorStore,
    eval_retriever: Retriever,
    eval_embedding_service: EmbeddingService,
    eval_document_processor: DocumentProcessor,
    eval_document_chunker: DocumentChunker,
) -> EvalEnvironment:
    """Unified evaluation test environment fixture."""
    return EvalEnvironment(
        user=eval_user,
        notebook=eval_notebook,
        vector_store=eval_vector_store,
        retriever=eval_retriever,
        embedding_service=eval_embedding_service,
        document_processor=eval_document_processor,
        document_chunker=eval_document_chunker,
        db=db,
    )


def load_eval_dataset() -> dict:
    """Load the gold evaluation dataset from disk."""
    dataset_path = Path(__file__).parent / "eval_dataset.json"
    with open(dataset_path, "r", encoding="utf-8") as file:
        return json.load(file)


def map_dataset_to_fixture_ids(dataset: dict, eval_env: EvalEnvironment) -> list[dict]:
    """Resolve logical source and note keys to actual runtime UUIDs."""
    mapped_questions = []
    for question in dataset["questions"]:
        resolved_question = dict(question)
        resolved_chunks = []
        for chunk in question.get("expected_chunks", []):
            chunk_copy = dict(chunk)
            if "source_key" in chunk:
                source_key = chunk["source_key"]
                if source_key in eval_env.source_ids:
                    chunk_copy["source_id"] = str(eval_env.source_ids[source_key])
            if "note_key" in chunk:
                note_key = chunk["note_key"]
                if note_key in eval_env.note_ids:
                    chunk_copy["note_id"] = str(eval_env.note_ids[note_key])
            resolved_chunks.append(chunk_copy)
        resolved_question["expected_chunks"] = resolved_chunks
        mapped_questions.append(resolved_question)
    return mapped_questions


@pytest.fixture
def eval_corpus_env(eval_env: EvalEnvironment) -> EvalEnvironment:
    """Provide an evaluation environment pre-populated with the evaluation corpus."""
    return populate_eval_corpus(eval_env)


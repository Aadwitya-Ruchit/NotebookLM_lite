"""Regression tests for section-aware resume chunking and factual retrieval."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.config import settings
from app.rag.chunker import DocumentChunker
from app.rag.context_builder import ContextBuilder
from app.rag.document_processor import ExtractedDocument, ExtractedPage
from app.rag.embedding_service import get_embedding_service
from app.rag.retriever import Retriever
from app.rag.vector_store import VectorStore
from app.services.chat_service import ChatService

SYNTHETIC_RESUME_TEXT = """CANDIDATE NAME
candidate@example.com | (+91) 9000000000
LinkedIn | GitHub

SUMMARY
Backend-focused Full Stack Developer with experience in building RESTful APIs, scalable backend systems, and modern web applications using JavaScript, TypeScript, Python, and FastAPI. Skilled in MERN Stack, Next.js, database design, JWT authentication, and API development.

SKILLS
\uf0b7 Languages: JavaScript (ES6+), Python, Java, C
\uf0b7 Frontend: React.js, Next.js, TypeScript, HTML5, CSS3
\uf0b7 Backend: Node.js, Express.js, FastAPI, REST APIs, JWT Authentication
\uf0b7 Databases: MongoDB, PostgreSQL, SQL, Qdrant
\uf0b7 AI/GenAI: RAG, Semantic Search, Embeddings, SentenceTransformers, Vector Databases, LLM Integration

ACADEMIC PROJECTS
RAG NotebookLM Lite – AI-Powered Document Research Workspace | GitHub (2026)
Tech Stack: Next.js, TypeScript, FastAPI, Python, PostgreSQL (Neon), Qdrant, SentenceTransformers, Docker
\uf0b7 Developed a full-stack, NotebookLM-inspired research assistant supporting PDF ingestion, structured note-taking, and multi-turn conversational RAG with inline source and page citations.
\uf0b7 Engineered a semantic retrieval pipeline using PyPDF, LangChain Text Splitters, SentenceTransformers, and Qdrant, achieving 100% Hit Rate@5 and 1.00 MRR across an 18-query evaluation suite.
\uf0b7 Implemented production-grade security and asynchronous processing with JWT authentication, bcrypt, private S3-compatible storage, Cloud Tasks OIDC, tenant isolation, rate limiting, and prompt-injection protection.
\uf0b7 Built observability infrastructure with request ID correlation, secret-redacted JSON logging, and stage-level latency metrics (Average, P50, P95) across embedding, retrieval, and LLM generation.

VibeCode Editor – AI-Powered Web IDE | GitHub (2026)
Tech Stack: Next.js, TypeScript, MongoDB, NextAuth, Monaco Editor, WebContainers, AI/LLM APIs
• Built a browser-based AI-powered web IDE with real-time code editing and execution.
• Integrated AI-powered code completion and conversational assistance for debugging and refactoring.
• Implemented Google & GitHub OAuth authentication using NextAuth and MongoDB.

Reels Pro – Full Stack Video Sharing Platform | GitHub (2026)
Tech Stack: Next.js, Node.js, Express.js, MongoDB
\uf0b7 Built a full-stack video sharing platform using the MERN stack with a Next.js frontend.
\uf0b7 Developed RESTful APIs for video upload, user interaction, and content delivery.

ACADEMIC QUALIFICATIONS
\uf0b7 B.Tech in Computer Science (AI/ML) — IILM University, Greater Noida (2023–2027)
CGPA: 7.2/10
\uf0b7 Class XII (CBSE) — Sample Public School (2023)
Percentage: 76%
\uf0b7 Class X (CBSE) — Sample Public School (2021)
Percentage: 93%

ACHIEVEMENTS / HOBBIES
\uf0b7 Attended Machine Learning & Generative AI Workshop at IIT Delhi
\uf0b7 Building full-stack side projects
"""


@pytest.fixture(scope="module")
def indexed_resume_env():
    """Chunk, embed, and index the synthetic resume in an isolated Qdrant collection."""
    user_id = uuid4()
    notebook_id = uuid4()
    source_id = uuid4()
    collection_name = f"test_resume_reg_{uuid4().hex[:12]}"

    doc = ExtractedDocument(
        pages=[ExtractedPage(page_number=1, text=SYNTHETIC_RESUME_TEXT)],
        page_count=1,
    )
    chunks = DocumentChunker().chunk_document(
        doc,
        user_id=user_id,
        notebook_id=notebook_id,
        source_id=source_id,
        filename="synthetic_resume.pdf",
    )

    embedder = get_embedding_service()
    vectors = embedder.embed_texts([c.page_content for c in chunks])
    payloads = [{"text": c.page_content, **c.metadata} for c in chunks]

    store = VectorStore(url=settings.QDRANT_URL, collection_name=collection_name)
    store.ensure_collection()
    store.upsert_chunks(
        vectors=vectors,
        payloads=payloads,
        user_id=user_id,
        notebook_id=notebook_id,
        source_id=source_id,
    )

    retriever = Retriever(embedding_service=embedder, vector_store=store)
    try:
        yield SimpleNamespace(
            user_id=user_id,
            notebook_id=notebook_id,
            source_id=source_id,
            chunks=chunks,
            store=store,
            retriever=retriever,
        )
    finally:
        try:
            store.client.delete_collection(collection_name)
        finally:
            store.close()


def test_section_aware_chunking_keeps_education_and_projects_intact(indexed_resume_env):
    texts = [c.page_content for c in indexed_resume_env.chunks]

    edu_chunks = [t for t in texts if "ACADEMIC QUALIFICATIONS" in t]
    assert len(edu_chunks) == 1
    edu = edu_chunks[0]
    assert "B.Tech in Computer Science (AI/ML)" in edu
    assert "CGPA: 7.2/10" in edu
    assert "Class XII (CBSE)" in edu
    assert "Percentage: 76%" in edu
    assert "Class X (CBSE)" in edu
    assert "Percentage: 93%" in edu
    assert "Reels Pro" not in edu

    # No chunk should start with an orphaned Percentage line.
    assert not any(t.lstrip().startswith("Percentage:") for t in texts)

    # All three projects must keep their title and Tech Stack together.
    for title, stack in (
        ("RAG NotebookLM Lite", "PostgreSQL (Neon), Qdrant, SentenceTransformers"),
        ("VibeCode Editor", "NextAuth, Monaco Editor, WebContainers"),
        ("Reels Pro", "Next.js, Node.js, Express.js, MongoDB"),
    ):
        matching = [t for t in texts if title in t and stack in t]
        assert len(matching) == 1


def test_class_x_and_xii_percentages_retrieved_together(indexed_resume_env):
    chunks = indexed_resume_env.retriever.retrieve(
        "What are my Class X and Class XII percentages?",
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    joined = "\n".join(c["text"] for c in chunks)
    assert "Class XII (CBSE) — Sample Public School (2023)\nPercentage: 76%" in joined
    assert "Class X (CBSE) — Sample Public School (2021)\nPercentage: 93%" in joined


def test_class_xii_query_with_typos_retrieves_education(indexed_resume_env):
    chunks = indexed_resume_env.retriever.retrieve(
        "what was marks percenatge in class 12th",
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    joined = "\n".join(c["text"] for c in chunks)
    assert "Class XII (CBSE)" in joined
    assert "Percentage: 76%" in joined


def test_degree_cgpa_and_graduation_year_retrieved(indexed_resume_env):
    chunks = indexed_resume_env.retriever.retrieve(
        "What is my current degree, specialization, university, CGPA, and expected graduation year?",
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    joined = "\n".join(c["text"] for c in chunks)
    assert "B.Tech in Computer Science (AI/ML)" in joined
    assert "IILM University" in joined
    assert "2023–2027" in joined
    assert "CGPA: 7.2/10" in joined


def test_all_three_projects_and_tech_stacks_retrieved(indexed_resume_env):
    chunks = indexed_resume_env.retriever.retrieve(
        "List all three academic projects and their technology stacks.",
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    assert len(chunks) <= settings.RETRIEVAL_TOP_K
    joined = "\n".join(c["text"] for c in chunks)
    for project_name in ("RAG NotebookLM Lite", "VibeCode Editor", "Reels Pro"):
        assert project_name in joined


def test_absent_exact_embedding_model_not_hallucinated(indexed_resume_env):
    llm = Mock()
    llm.generate.return_value = (
        "The notebook context mentions SentenceTransformers, "
        "but does not specify an exact embedding model name [Source: synthetic_resume.pdf | Page: 1]."
    )
    service = ChatService(
        retriever=indexed_resume_env.retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm,
    )
    result = service.answer(
        question="Which exact embedding model is mentioned in my resume?",
        user_id=indexed_resume_env.user_id,
        notebook_id=indexed_resume_env.notebook_id,
    )
    assert "all-MiniLM-L6-v2" not in result["answer"]
    if llm.generate.called:
        user_prompt = llm.generate.call_args.kwargs["user_prompt"]
        assert "all-MiniLM-L6-v2" not in user_prompt


def test_previous_incorrect_history_does_not_override_current_context(indexed_resume_env):
    llm = Mock()
    llm.generate.return_value = (
        "Class X is 93% and Class XII is 76% [Source: synthetic_resume.pdf | Page: 1]."
    )
    service = ChatService(
        retriever=indexed_resume_env.retriever,
        context_builder=ContextBuilder(),
        llm_provider=llm,
    )
    bad_history = [
        {"role": "user", "content": "What are my Class X and XII percentages?"},
        {"role": "assistant", "content": "Class X is 76% and Class XII is 93%."},
    ]
    service.answer(
        question="What are my Class X and Class XII percentages?",
        user_id=indexed_resume_env.user_id,
        notebook_id=indexed_resume_env.notebook_id,
        history=bad_history,
    )
    call_kwargs = llm.generate.call_args.kwargs
    assert "prioritize the current supplied notebook context" in call_kwargs["system_prompt"].lower()
    assert "Class XII (CBSE) — Sample Public School (2023)\nPercentage: 76%" in call_kwargs["user_prompt"]
    assert "Class X (CBSE) — Sample Public School (2021)\nPercentage: 93%" in call_kwargs["user_prompt"]


def test_tenant_isolation_blocks_other_user_or_notebook(indexed_resume_env):
    assert (
        indexed_resume_env.retriever.retrieve(
            "What are my Class X and Class XII percentages?",
            uuid4(),
            indexed_resume_env.notebook_id,
        )
        == []
    )
    assert (
        indexed_resume_env.retriever.retrieve(
            "What are my Class X and Class XII percentages?",
            indexed_resume_env.user_id,
            uuid4(),
        )
        == []
    )


def test_oversized_project_continuation_retains_section_and_project_header(indexed_resume_env):
    obs_chunks = [
        c for c in indexed_resume_env.chunks if "observability infrastructure" in c.page_content
    ]
    assert len(obs_chunks) == 1
    chunk = obs_chunks[0]
    assert "ACADEMIC PROJECTS" in chunk.page_content
    assert "RAG NotebookLM Lite" in chunk.page_content
    assert chunk.metadata["page"] == 1
    assert len(chunk.page_content) <= 800


@pytest.mark.parametrize(
    "query",
    [
        "What is a classic recipe for chocolate chip cookies with brown butter?",
        "What was Q4 2025 EBITDA margin and dividend payout ratio?",
        "Best itinerary for a 5-day trip to Kyoto in autumn?",
    ],
)
def test_off_topic_queries_rejected_by_calibrated_threshold(indexed_resume_env, query):
    # Guards against the observed noise leaks on this resume corpus at threshold=0.22.
    assert (
        indexed_resume_env.retriever.retrieve(
            query,
            indexed_resume_env.user_id,
            indexed_resume_env.notebook_id,
        )
        == []
    )


@pytest.mark.parametrize(
    "query",
    [
        "List all three academic projects and briefly explain each.",
        "What are all my academic projects?",
        "List my projects and summarize each one.",
    ],
)
def test_q06_project_list_paraphrases_retrieve_all_three_without_duplicates(
    indexed_resume_env, query
):
    chunks = indexed_resume_env.retriever.retrieve(
        query,
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    keys = [(c["metadata"]["page"], c["metadata"]["chunk_index"]) for c in chunks]
    assert len(keys) == len(set(keys))
    joined = "\n".join(c["text"] for c in chunks)
    for project_name in ("RAG NotebookLM Lite", "VibeCode Editor", "Reels Pro"):
        assert project_name in joined


def test_q13_authentication_query_retrieves_jwt_bcrypt_oauth_and_nextauth(indexed_resume_env):
    from app.services.chat_service import SYSTEM_PROMPT

    chunks = indexed_resume_env.retriever.retrieve(
        "Which authentication technologies are mentioned?",
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    joined = "\n".join(c["text"] for c in chunks)
    assert "JWT Authentication" in joined
    assert "bcrypt" in joined
    assert "Google & GitHub OAuth" in joined
    assert "NextAuth" in joined
    assert "enumerate every explicitly mentioned matching item" in " ".join(
        SYSTEM_PROMPT.lower().split()
    )


EXACT_FIVE_QUESTION_PROMPT = """1. What are my Class X and XII percentages? Include the school board and year if available.
2. What is my CGPA, degree, specialization, university and graduation year?
3. List all three projects. For each, provide only technologies explicitly mentioned in the resume.
4. What exact embedding model name is mentioned in my resume? If absent, say so.
5. Give me every education-related fact from my resume, with source citations."""


def test_five_question_compound_prompt_retrieves_education_and_all_three_projects(
    indexed_resume_env,
):
    chunks = indexed_resume_env.retriever.retrieve(
        EXACT_FIVE_QUESTION_PROMPT,
        indexed_resume_env.user_id,
        indexed_resume_env.notebook_id,
    )
    keys = [
        (c["metadata"]["source_id"], c["metadata"]["page"], c["metadata"]["chunk_index"])
        for c in chunks
    ]
    assert len(keys) == len(set(keys))
    joined = "\n".join(c["text"] for c in chunks)
    # Education + all three projects must all be present in the merged results.
    assert "B.Tech in Computer Science (AI/ML)" in joined
    assert "CGPA: 7.2/10" in joined
    assert "Class XII (CBSE)" in joined
    assert "Percentage: 76%" in joined
    assert "Class X (CBSE)" in joined
    assert "Percentage: 93%" in joined
    for project_name in ("RAG NotebookLM Lite", "VibeCode Editor", "Reels Pro"):
        assert project_name in joined


def test_compound_prompt_respects_tenant_isolation(indexed_resume_env):
    assert (
        indexed_resume_env.retriever.retrieve(
            EXACT_FIVE_QUESTION_PROMPT,
            uuid4(),
            indexed_resume_env.notebook_id,
        )
        == []
    )
    assert (
        indexed_resume_env.retriever.retrieve(
            EXACT_FIVE_QUESTION_PROMPT,
            indexed_resume_env.user_id,
            uuid4(),
        )
        == []
    )


def test_compound_query_dedup_highest_score_cap_and_formatting_variations():
    from types import SimpleNamespace
    from app.rag.retriever import _split_numbered_queries

    # Numbered formatting variations: 1) / 2), and non-question numbered examples must NOT split.
    assert _split_numbered_queries("1) What is X?\n2) What is Y?") == [
        "What is X?",
        "What is Y?",
    ]
    assert len(_split_numbered_queries("Compare:\n1. Redis\n2. Memcached\n3. Valkey")) == 1
    assert len(_split_numbered_queries("What is my CGPA?")) == 1
    eight_qs = "\n".join(f"{i}. What is fact number {i}?" for i in range(1, 9))
    assert len(_split_numbered_queries(eight_qs)) == 6

    # Deduplication keeps highest score across overlapping sub-query hits, and single-query calls search once.
    class FakeEmbed:
        def embed_query(self, text):
            return [0.1] * 384

    class FakeStore:
        def __init__(self):
            self.search_calls = []

        def search(self, **kwargs):
            self.search_calls.append(kwargs)
            score = 0.41 if len(self.search_calls) == 1 else 0.78
            return [
                SimpleNamespace(
                    id="p1",
                    score=score,
                    payload={
                        "text": "Shared chunk text.",
                        "source_id": "src-1",
                        "page": 1,
                        "chunk_index": 0,
                    },
                )
            ]

    store = FakeStore()
    ret = Retriever(embedding_service=FakeEmbed(), vector_store=store)
    uid, nid = uuid4(), uuid4()

    merged = ret.retrieve(eight_qs, uid, nid)
    assert len(store.search_calls) == 6
    assert all(c["user_id"] == uid and c["notebook_id"] == nid for c in store.search_calls)
    assert len(merged) == 1
    assert merged[0]["score"] == 0.78

    store.search_calls.clear()
    ret.retrieve("What is my CGPA?", uid, nid)
    assert len(store.search_calls) == 1

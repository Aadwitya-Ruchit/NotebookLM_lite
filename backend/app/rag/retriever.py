"""Tenant-safe retrieval of relevant notebook chunks."""

import logging
import re
import time
from uuid import UUID

from qdrant_client import models

from app.core.logger import log_event
from app.core.metrics import metrics_collector
from app.core.config import settings
from app.rag.embedding_service import EmbeddingService, get_embedding_service
from app.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)
_UNSET = object()
_SECTION_HEADING_RE = re.compile(r"^[A-Z][A-Z0-9\s/&,\-]{2,50}$")
_PROJECT_HEADER_RE = re.compile(r"^.+\|\s*.+\(\d{4}\)\s*$")
_LIST_QUERY_RE = re.compile(
    r"\b(?:list|all|every|each|enumerate|summarize|overview|what\s+are)\b",
    re.IGNORECASE,
)
_DOC_OVERVIEW_RE = re.compile(
    r"\b(?:"
    r"main\s+(?:topics?|concepts?|themes?|points?|ideas?|sections?)|"
    r"(?:important|key|core|primary|major)\s+(?:topics?|concepts?|themes?|points?|claims?|facts?)|"
    r"relationship\s+between\b.*\b(?:concepts?|topics?|themes?|sections?|ideas?)|"
    r"(?:summarize|summary\s+of|overview\s+of)\s+(?:this|the)\s+(?:document|doc|pdf|notebook|file|paper|source)|"
    r"(?:topics?|concepts?|points?|claims?|facts?)\s+(?:covered|discussed|mentioned)\s+in\s+(?:this|the)\s+(?:document|doc|pdf|notebook|file|paper|source)|"
    r"multiple\s+sections\s+of\s+(?:this|the)\s+(?:document|doc|pdf|notebook|file|paper|source)|"
    r"important\s+factual\s+claim|"
    r"factual\s+claim\s+in\s+(?:this|the)\s+(?:document|doc|pdf|notebook|file|paper|source)"
    r")\b",
    re.IGNORECASE,
)
_SPECIFIC_FACT_EXCLUSION_RE = re.compile(
    r"\b(?:isbn|publication\s+date|publish(?:ed)?\s+date|date\s+of\s+birth|dob|salary|ctc|mentor|copyright)\b",
    re.IGNORECASE,
)
_NUMBERED_ITEM_RE = re.compile(r"^\s*\d+[.)]\s+(\S.*)$")
_QUESTION_START_RE = re.compile(
    r"^(?:what|which|who|where|when|why|how|list|give|show|explain|describe|"
    r"compare|summarize|identify|name|state|provide|tell|find|extract|mention|are|is|do|does|did|can)\b",
    re.IGNORECASE,
)
_MAX_SUB_QUERIES = 6


def _is_document_overview_query(query: str) -> bool:
    """Detect whole-document overview/meta prompts that need coverage beyond dense similarity."""
    if _SPECIFIC_FACT_EXCLUSION_RE.search(query):
        return False
    return bool(_DOC_OVERVIEW_RE.search(query))


def _is_independent_question(text: str) -> bool:
    stripped = text.strip()
    return len(stripped.split()) >= 3 and (
        "?" in stripped or bool(_QUESTION_START_RE.match(stripped))
    )


def _split_numbered_queries(query: str, max_queries: int = _MAX_SUB_QUERIES) -> list[str]:
    """Split a compound prompt into independent numbered sub-queries when >= 2 qualify."""
    items: list[str] = []
    for raw_line in query.splitlines():
        match = _NUMBERED_ITEM_RE.match(raw_line)
        if match:
            items.append(match.group(1).strip())
        elif items and raw_line.strip():
            items[-1] = f"{items[-1]} {raw_line.strip()}"

    valid = [item for item in items if _is_independent_question(item)]
    if len(valid) < 2:
        return [query]
    return valid[:max_queries]


def _chunk_dedup_key(chunk: dict) -> tuple:
    meta = chunk.get("metadata") or {}
    content_type = meta.get("content_type", "source")
    if content_type == "note":
        nid = meta.get("note_id")
        if nid is not None or meta.get("chunk_index") is not None:
            return ("note", str(nid), meta.get("chunk_index"))
    else:
        sid = meta.get("source_id")
        if sid is not None or meta.get("chunk_index") is not None:
            return ("source", str(sid), str(meta.get("page")), meta.get("chunk_index"))
    return ("raw", chunk.get("text"))


def _norm_term(word: str) -> str:
    w = word.lower()
    if len(w) > 3 and w.endswith("s"):
        return w[:-1]
    return w


def _chunk_identity(text: str) -> tuple[str | None, str | None]:
    """Extract (section_heading, project_header) from formatted chunk text."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None, None
    section = lines[0] if _SECTION_HEADING_RE.fullmatch(lines[0]) else None
    project = (
        lines[1]
        if section is not None and len(lines) > 1 and _PROJECT_HEADER_RE.match(lines[1])
        else None
    )
    return section, project


class Retriever:
    """Embed a query and retrieve chunks from an owned notebook."""

    def __init__(
        self,
        embedding_service: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
        score_threshold: float | None = _UNSET,
    ) -> None:
        self.embedding_service = embedding_service or get_embedding_service()
        # shortcut: per-request VectorStore client, upgrade to pooled client if connection overhead matters
        self.vector_store = vector_store or VectorStore(url=settings.QDRANT_URL)
        self.default_score_threshold = (
            getattr(settings, "RETRIEVAL_SCORE_THRESHOLD", None)
            if score_threshold is _UNSET
            else score_threshold
        )

    def retrieve(
        self,
        query: str,
        user_id: UUID,
        notebook_id: UUID,
        top_k: int | None = None,
        score_threshold: float | None = _UNSET,
    ) -> list[dict]:
        """Return relevant chunks scoped to one user and notebook."""
        if not query or not query.strip():
            raise ValueError("Query must not be empty.")

        if not user_id or not notebook_id:
            raise ValueError("user_id and notebook_id are required.")

        resolved_top_k = settings.RETRIEVAL_TOP_K if top_k is None else top_k
        if resolved_top_k <= 0:
            raise ValueError("top_k must be greater than zero.")
        top_k = resolved_top_k

        sub_queries = _split_numbered_queries(query, max_queries=_MAX_SUB_QUERIES)
        if len(sub_queries) > 1:
            return self._retrieve_multi(
                sub_queries=sub_queries,
                user_id=user_id,
                notebook_id=notebook_id,
                top_k=top_k,
                score_threshold=score_threshold,
            )

        return self._retrieve_single(
            query=query,
            user_id=user_id,
            notebook_id=notebook_id,
            top_k=top_k,
            score_threshold=score_threshold,
        )

    def _retrieve_multi(
        self,
        *,
        sub_queries: list[str],
        user_id: UUID,
        notebook_id: UUID,
        top_k: int,
        score_threshold: float | None,
    ) -> list[dict]:
        """Run tenant-scoped retrieval per sub-query and merge keeping highest score."""
        merged: dict[tuple, dict] = {}
        for sub_query in sub_queries:
            for chunk in self._retrieve_single(
                query=sub_query,
                user_id=user_id,
                notebook_id=notebook_id,
                top_k=top_k,
                score_threshold=score_threshold,
            ):
                key = _chunk_dedup_key(chunk)
                existing = merged.get(key)
                if existing is None:
                    merged[key] = dict(chunk)
                else:
                    new_score = chunk.get("score")
                    old_score = existing.get("score")
                    if isinstance(new_score, (int, float)) and (
                        not isinstance(old_score, (int, float)) or new_score > old_score
                    ):
                        existing["score"] = new_score

        return sorted(
            merged.values(),
            key=lambda c: float(c["score"]) if isinstance(c.get("score"), (int, float)) else 0.0,
            reverse=True,
        )

    def _retrieve_single(
        self,
        *,
        query: str,
        user_id: UUID,
        notebook_id: UUID,
        top_k: int,
        score_threshold: float | None,
    ) -> list[dict]:
        """Embed one query, search Qdrant with tenant filters, and hydrate siblings."""
        nb_id_str = str(notebook_id)

        # 1. Query Embedding
        log_event(
            logger,
            event="query_embedding",
            status="started",
            notebook_id=nb_id_str,
            query_length=len(query.strip()),
        )
        t_embed_start = time.perf_counter()
        try:
            query_vector = self.embedding_service.embed_query(query)
            embed_duration_ms = round((time.perf_counter() - t_embed_start) * 1000, 2)
            metrics_collector.record_embedding(embed_duration_ms, success=True)
            log_event(
                logger,
                event="query_embedding",
                status="completed",
                duration_ms=embed_duration_ms,
                notebook_id=nb_id_str,
            )
        except Exception as exc:
            embed_duration_ms = round((time.perf_counter() - t_embed_start) * 1000, 2)
            metrics_collector.record_embedding(embed_duration_ms, success=False)
            log_event(
                logger,
                event="query_embedding",
                level=logging.ERROR,
                status="failed",
                duration_ms=embed_duration_ms,
                notebook_id=nb_id_str,
                error=type(exc).__name__,
            )
            raise

        # 2. Vector Search
        resolved_threshold = (
            self.default_score_threshold
            if score_threshold is _UNSET
            else score_threshold
        )
        log_event(
            logger,
            event="vector_search",
            status="started",
            notebook_id=nb_id_str,
            top_k=top_k,
            score_threshold=resolved_threshold,
        )
        t_search_start = time.perf_counter()
        try:
            results = self.vector_store.search(
                query_vector=query_vector,
                user_id=user_id,
                notebook_id=notebook_id,
                limit=top_k,
                score_threshold=resolved_threshold,
            )
            search_duration_ms = round((time.perf_counter() - t_search_start) * 1000, 2)
        except Exception as exc:
            search_duration_ms = round((time.perf_counter() - t_search_start) * 1000, 2)
            metrics_collector.record_vector_search(search_duration_ms, chunk_count=0, success=False)
            log_event(
                logger,
                event="vector_search",
                level=logging.ERROR,
                status="failed",
                duration_ms=search_duration_ms,
                notebook_id=nb_id_str,
                top_k=top_k,
                error=type(exc).__name__,
            )
            raise

        retrieved_chunks = []
        chunks_meta = []

        for result in results:
            payload = result.payload or {}
            text = payload.get("text")

            # Ignore malformed points rather than passing invalid context onward.
            if not isinstance(text, str) or not text.strip():
                continue

            metadata = {
                key: value
                for key, value in payload.items()
                if key != "text"
            }
            retrieved_chunks.append(
                {
                    "text": text,
                    "score": result.score,
                    "metadata": metadata,
                }
            )

            content_type = metadata.get("content_type", "source")
            chunk_info = {
                "chunk_id": str(getattr(result, "id", None) or metadata.get("chunk_id") or metadata.get("chunk_index") or ""),
                "content_type": content_type,
                "score": round(result.score, 4) if isinstance(result.score, (int, float)) else result.score,
            }
            if content_type == "note":
                chunk_info["note_id"] = str(metadata.get("note_id")) if metadata.get("note_id") else None
            else:
                chunk_info["source_id"] = str(metadata.get("source_id")) if metadata.get("source_id") else None
                chunk_info["page"] = metadata.get("page")

            chunks_meta.append(chunk_info)

        retrieved_chunks = self._hydrate_siblings(
            query=query,
            user_id=user_id,
            notebook_id=notebook_id,
            retrieved_chunks=retrieved_chunks,
        )

        if _is_document_overview_query(query) and len(retrieved_chunks) < top_k:
            retrieved_chunks = self._hydrate_document_overview(
                user_id=user_id,
                notebook_id=notebook_id,
                retrieved_chunks=retrieved_chunks,
                top_k=top_k,
            )

        metrics_collector.record_vector_search(
            search_duration_ms, chunk_count=len(retrieved_chunks), success=True
        )
        log_event(
            logger,
            event="vector_search",
            status="completed",
            duration_ms=search_duration_ms,
            notebook_id=nb_id_str,
            top_k=top_k,
            retrieved_count=len(retrieved_chunks),
            chunks=chunks_meta,
        )

        return retrieved_chunks

    def _hydrate_siblings(
        self,
        *,
        query: str,
        user_id: UUID,
        notebook_id: UUID,
        retrieved_chunks: list[dict],
        max_hydrated: int = 8,
    ) -> list[dict]:
        """Hydrate split-entry siblings and list-query section siblings within the same tenant source."""
        if not retrieved_chunks:
            return retrieved_chunks

        scroll_fn = getattr(getattr(self.vector_store, "client", None), "scroll", None)
        if not callable(scroll_fn):
            return retrieved_chunks

        query_terms = {_norm_term(w) for w in re.findall(r"[a-zA-Z]{3,}", query)}
        is_list_query = bool(_LIST_QUERY_RE.search(query))

        # Collect (source_id, section_heading) and (source_id, section_heading, project_header) triggers.
        project_triggers: dict[str, set[tuple[str, str]]] = {}
        section_triggers: dict[str, set[str]] = {}
        existing_keys: set[tuple[str | None, str | None, int | None]] = set()
        min_score_by_source: dict[str, float] = {}

        for chunk in retrieved_chunks:
            meta = chunk.get("metadata") or {}
            source_id = meta.get("source_id")
            if meta.get("content_type", "source") != "source" or not source_id:
                continue
            sid = str(source_id)
            existing_keys.add((sid, str(meta.get("page")), meta.get("chunk_index")))
            score = chunk.get("score")
            if isinstance(score, (int, float)):
                prev = min_score_by_source.get(sid)
                min_score_by_source[sid] = float(score) if prev is None else min(prev, float(score))

            section, project = _chunk_identity(chunk.get("text") or "")
            if section and project:
                project_triggers.setdefault(sid, set()).add((section, project))
            if section and (
                (is_list_query and ({_norm_term(w) for w in re.findall(r"[a-zA-Z]{3,}", section)} & query_terms))
                or (len(section) >= 6 and section.lower() in query.lower())
            ):
                section_triggers.setdefault(sid, set()).add(section)

        target_source_ids = set(project_triggers) | set(section_triggers)
        if not target_source_ids:
            return retrieved_chunks

        hydrated: list[dict] = []
        for sid in sorted(target_source_ids):
            tenant_source_filter = models.Filter(
                must=[
                    models.FieldCondition(key="user_id", match=models.MatchValue(value=str(user_id))),
                    models.FieldCondition(key="notebook_id", match=models.MatchValue(value=str(notebook_id))),
                    models.FieldCondition(key="source_id", match=models.MatchValue(value=sid)),
                ]
            )
            points, _ = scroll_fn(
                collection_name=self.vector_store.collection_name,
                scroll_filter=tenant_source_filter,
                limit=100,
                with_payload=True,
                with_vectors=False,
            )
            # Keep sibling order deterministic by chunk_index.
            candidates = sorted(
                points,
                key=lambda p: ((p.payload or {}).get("page") or 0, (p.payload or {}).get("chunk_index") or 0),
            )
            proj_set = project_triggers.get(sid, set())
            sec_set = section_triggers.get(sid, set())
            fallback_score = min_score_by_source.get(sid, 0.0)

            for pt in candidates:
                if len(hydrated) >= max_hydrated:
                    break
                pl = pt.payload or {}
                txt = pl.get("text")
                if not isinstance(txt, str) or not txt.strip():
                    continue
                key = (sid, str(pl.get("page")), pl.get("chunk_index"))
                if key in existing_keys:
                    continue
                section, project = _chunk_identity(txt)
                if (section and project and (section, project) in proj_set) or (
                    section and section in sec_set
                ):
                    existing_keys.add(key)
                    hydrated.append(
                        {
                            "text": txt,
                            "score": fallback_score,
                            "metadata": {k: v for k, v in pl.items() if k != "text"},
                        }
                    )

        return retrieved_chunks + hydrated

    def _hydrate_document_overview(
        self,
        *,
        user_id: UUID,
        notebook_id: UUID,
        retrieved_chunks: list[dict],
        top_k: int,
    ) -> list[dict]:
        """Add diverse tenant-scoped chunks up to top_k for document-overview queries."""
        scroll_fn = getattr(getattr(self.vector_store, "client", None), "scroll", None)
        if not callable(scroll_fn):
            return retrieved_chunks

        tenant_filter = models.Filter(
            must=[
                models.FieldCondition(key="user_id", match=models.MatchValue(value=str(user_id))),
                models.FieldCondition(key="notebook_id", match=models.MatchValue(value=str(notebook_id))),
            ]
        )
        points, _ = scroll_fn(
            collection_name=self.vector_store.collection_name,
            scroll_filter=tenant_filter,
            limit=200,
            with_payload=True,
            with_vectors=False,
        )
        if not points:
            return retrieved_chunks

        ordered = sorted(
            points,
            key=lambda p: (
                str((p.payload or {}).get("source_id") or (p.payload or {}).get("note_id") or ""),
                (p.payload or {}).get("page") or 0,
                (p.payload or {}).get("chunk_index") or 0,
            ),
        )
        existing_keys = {_chunk_dedup_key(c) for c in retrieved_chunks}
        remaining: list[dict] = []
        for pt in ordered:
            pl = pt.payload or {}
            txt = pl.get("text")
            if not isinstance(txt, str) or not txt.strip():
                continue
            cand = {
                "text": txt,
                "score": 0.0,
                "metadata": {k: v for k, v in pl.items() if k != "text"},
            }
            key = _chunk_dedup_key(cand)
            if key in existing_keys:
                continue
            existing_keys.add(key)
            remaining.append(cand)

        need = max(0, top_k - len(retrieved_chunks))
        if need <= 0 or not remaining:
            return retrieved_chunks
        if len(remaining) <= need:
            return retrieved_chunks + remaining

        # Sample evenly across the document so long multi-page PDFs cover start/middle/end.
        if need == 1:
            selected = [remaining[0]]
        else:
            step = (len(remaining) - 1) / (need - 1)
            idxs = [round(i * step) for i in range(need)]
            selected = [remaining[i] for i in dict.fromkeys(idxs)]
        return retrieved_chunks + selected

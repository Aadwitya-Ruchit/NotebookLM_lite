"""Deterministic tests for citation metadata validation."""

from unittest.mock import Mock
from uuid import uuid4

from app.schemas.chat import SourceReference
from app.services.chat_service import ChatService
from tests.eval.citation_validator import (
    INLINE_CITATION_VALIDATION_SUPPORTED,
    validate_citations,
)


def _sample_retrieved_chunks():
    return [
        {
            "text": "NovaTree uses a two-tier LSM-tree layout.",
            "score": 0.91,
            "metadata": {
                "content_type": "source",
                "source_id": "src-pdf-1",
                "filename": "nebuladb_architecture.pdf",
                "page": 1,
                "chunk_index": 0,
            },
        },
        {
            "text": "Minimum production cluster size is 5 nodes.",
            "score": 0.87,
            "metadata": {
                "content_type": "note",
                "note_id": "note-deploy-1",
                "title": "Cluster Deployment",
                "chunk_index": 0,
            },
        },
    ]


def test_valid_pdf_citation():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="source",
            source_id="src-pdf-1",
            filename="nebuladb_architecture.pdf",
            page=1,
            score=0.91,
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is True
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 0
    assert result["duplicate_count"] == 0
    assert result["inline_validation_supported"] is True


def test_valid_note_citation():
    retrieved = _sample_retrieved_chunks()
    citations = [
        {
            "type": "note",
            "note_id": "note-deploy-1",
            "title": "Cluster Deployment",
            "score": 0.87,
        }
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is True
    assert result["valid_count"] == 1
    assert result["invalid_count"] == 0


def test_wrong_source_id_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="source",
            source_id="src-wrong-999",
            filename="nebuladb_architecture.pdf",
            page=1,
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["valid_count"] == 0
    assert result["invalid_count"] == 1
    assert "not in retrieved chunks" in result["errors"][0]


def test_wrong_page_number_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="source",
            source_id="src-pdf-1",
            filename="nebuladb_architecture.pdf",
            page=99,
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["invalid_count"] == 1
    assert "Page mismatch" in result["errors"][0]


def test_invalid_note_id_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(
            type="note",
            note_id="note-nonexistent",
            title="Cluster Deployment",
        )
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["invalid_count"] == 1
    assert "not in retrieved chunks" in result["errors"][0]


def test_citation_referring_to_non_retrieved_chunk_rejected():
    """Empty retrieval means any returned citation is ungrounded."""
    citations = [
        SourceReference(
            type="source",
            source_id="src-pdf-1",
            page=1,
        )
    ]

    result = validate_citations(citations, retrieved_chunks=[])

    assert result["is_valid"] is False
    assert result["invalid_count"] == 1


def test_missing_citation_identifiers_rejected():
    retrieved = _sample_retrieved_chunks()
    citations = [
        SourceReference(type="source", source_id=None, page=1),
        SourceReference(type="source", source_id="src-pdf-1", page=None),
        SourceReference(type="note", note_id=""),
        SourceReference(type="unknown", source_id="src-pdf-1"),
    ]

    result = validate_citations(citations, retrieved)

    assert result["is_valid"] is False
    assert result["valid_count"] == 0
    assert result["invalid_count"] == 4


def test_duplicate_citation_behavior():
    retrieved = _sample_retrieved_chunks()
    duplicate_citations = [
        SourceReference(type="source", source_id="src-pdf-1", page=1),
        SourceReference(type="source", source_id="src-pdf-1", page=1),
        SourceReference(type="note", note_id="note-deploy-1"),
        SourceReference(type="note", note_id="note-deploy-1"),
    ]

    strict_result = validate_citations(
        duplicate_citations, retrieved, allow_duplicates=False
    )
    assert strict_result["is_valid"] is False
    assert strict_result["valid_count"] == 2
    assert strict_result["duplicate_count"] == 2
    assert strict_result["invalid_count"] == 2

    dedup_result = validate_citations(
        duplicate_citations, retrieved, allow_duplicates=True
    )
    assert dedup_result["is_valid"] is True
    assert dedup_result["valid_count"] == 2
    assert dedup_result["duplicate_count"] == 2
    assert dedup_result["invalid_count"] == 0


def test_chat_service_generated_citations_pass_validation():
    """Citations produced by ChatService.answer() must match retrieved chunks and deduplicate."""
    retrieved = _sample_retrieved_chunks() + [
        {
            "text": "Additional text from page 1 of same PDF.",
            "score": 0.85,
            "metadata": {
                "content_type": "source",
                "source_id": "src-pdf-1",
                "filename": "nebuladb_architecture.pdf",
                "page": 1,
                "chunk_index": 1,
            },
        }
    ]

    retriever = Mock()
    retriever.retrieve.return_value = retrieved

    llm_provider = Mock()
    llm_provider.generate.return_value = (
        "NovaTree uses a two-tier LSM-tree layout [Source: nebuladb_architecture.pdf | Page: 1] "
        "and requires 5 nodes. [Note: Cluster Deployment | Note ID: note-deploy-1]"
    )

    service = ChatService(retriever=retriever, llm_provider=llm_provider)
    response = service.answer(
        question="How does NovaTree work?",
        user_id=uuid4(),
        notebook_id=uuid4(),
    )

    validation = validate_citations(response["sources"], retrieved)
    assert validation["is_valid"] is True
    assert validation["valid_count"] == 2
    assert validation["duplicate_count"] == 0
    assert INLINE_CITATION_VALIDATION_SUPPORTED is True


def test_inline_citation_validation_valid_pdf_note_and_stacked():
    from app.rag.citation_validator import validate_inline_citations

    retrieved = [
        {
            "text": "The default MemTable size threshold is 128 MB before flushing to SSTables.",
            "score": 0.85,
            "metadata": {
                "content_type": "source",
                "source_id": "src-pdf-1",
                "filename": "nebuladb_architecture.pdf",
                "page": 1,
            },
        },
        {
            "text": "Title: Cluster Deployment\n\nProduction clusters require a minimum of 5 nodes.",
            "score": 0.82,
            "metadata": {
                "content_type": "note",
                "note_id": "note-deploy-1",
                "title": "Cluster Deployment",
            },
        },
    ]

    answer = (
        "The MemTable threshold defaults to 128 MB, and production clusters require 5 nodes. "
        "[Source: nebuladb_architecture.pdf | Page: 1] "
        "[Note: Cluster Deployment | Note ID: note-deploy-1]"
    )
    res = validate_inline_citations(answer, retrieved)
    assert res["is_valid"] is True
    assert res["citation_count"] == 2
    assert res["valid_citation_count"] == 2
    assert res["failure_categories"] == []


def test_inline_citation_validation_detects_all_failure_modes():
    from app.rag.citation_validator import validate_inline_citations

    retrieved = _sample_retrieved_chunks()

    # 1. Invalid source reference
    bad_src = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout. [Source: nonexistent.pdf | Page: 1]",
        retrieved,
    )
    assert bad_src["is_valid"] is False
    assert "invalid_source_reference" in bad_src["failure_categories"]

    # 2. Mismatched page association
    bad_page = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout. [Source: nebuladb_architecture.pdf | Page: 99]",
        retrieved,
    )
    assert bad_page["is_valid"] is False
    assert "page_mismatch" in bad_page["failure_categories"]

    # 3. Mismatched note title
    bad_note_title = validate_inline_citations(
        "Minimum production cluster size is 5 nodes. [Note: Wrong Title | Note ID: note-deploy-1]",
        retrieved,
    )
    assert bad_note_title["is_valid"] is False
    assert "mismatched_source" in bad_note_title["failure_categories"]

    # 4. Unsupported claim (wrong numeric claim + unrelated topic cited to valid source)
    unsupported = validate_inline_citations(
        "Quantum routers achieve 9000 petabits per second throughput. [Source: nebuladb_architecture.pdf | Page: 1]",
        retrieved,
    )
    assert unsupported["is_valid"] is False
    assert "unsupported_claim" in unsupported["failure_categories"]

    # 5. Missing citations when citations are required
    missing = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout.",
        retrieved,
    )
    assert missing["is_valid"] is False
    assert "missing_citations" in missing["failure_categories"]

    # 6. Abstention does not require citations
    abstain = validate_inline_citations(
        "I couldn't find relevant information in this notebook to answer that.",
        retrieved,
    )
    assert abstain["is_valid"] is True
    assert abstain["is_abstention"] is True


def test_chat_service_runs_runtime_citation_validation_and_records_metrics(caplog):
    import json
    import logging
    from app.core.metrics import metrics_collector

    metrics_collector.reset()
    retrieved = _sample_retrieved_chunks()
    retriever = Mock()
    retriever.retrieve.return_value = retrieved

    llm_provider = Mock()
    llm_provider.generate.return_value = (
        "NovaTree uses a two-tier LSM-tree layout. "
        "[Source: nebuladb_architecture.pdf | Page: 1]"
    )

    service = ChatService(retriever=retriever, llm_provider=llm_provider)
    with caplog.at_level(logging.INFO):
        result = service.answer(
            question="How is storage laid out?",
            user_id=uuid4(),
            notebook_id=uuid4(),
        )

    assert "answer" in result and "sources" in result
    summary = metrics_collector.get_summary()
    assert summary["rag_quality"]["citation_validation"]["status"] == "available"
    assert summary["rag_quality"]["citation_validation"]["total_validated"] == 1
    assert summary["rag_quality"]["citation_validation"]["failure_count"] == 0
    assert summary["latency_ms"]["citation_validation"]["count"] == 1

    cit_events = [
        json.loads(r.message)
        for r in caplog.records
        if r.name == "app.services.chat_service" and '"citation_validation"' in r.message
    ]
    assert len(cit_events) == 1
    assert cit_events[0]["is_valid"] is True
    metrics_collector.reset()


def test_inline_validator_recognizes_provide_abstentions_and_still_checks_normal_answers():
    from app.rag.citation_validator import validate_inline_citations

    retrieved = _sample_retrieved_chunks()

    abstention_answers = [
        "The document does not provide this information.",
        "The uploaded files do not provide an answer.",
        "The notebook context does not specify the exact model name.",
        "The supplied sources do not specify that value.",
        "The document doesn't specify this detail.",
        "The notebook context does not contain any information about that.",
        "I couldn't find enough information in the context.",
        "This detail is not mentioned in the supplied context.",
    ]
    for answer in abstention_answers:
        res = validate_inline_citations(answer, retrieved)
        assert res["is_abstention"] is True, f"Expected abstention for: {answer}"
        assert res["is_valid"] is True, f"Expected valid abstention for: {answer}"
        assert res["requires_citations"] is False

    # Normal factual answers without citations must still fail validation.
    normal = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout and specifies 5 nodes.",
        retrieved,
    )
    assert normal["is_abstention"] is False
    assert normal["is_valid"] is False
    assert normal["requires_citations"] is True
    assert "missing_citations" in normal["failure_categories"]


def test_inline_validator_allows_verified_prose_page_ref_but_rejects_unverified_page():
    from app.rag.citation_validator import validate_inline_citations

    retrieved = _sample_retrieved_chunks()
    verified_ref = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout, found on page 1 of the document. "
        "[Source: nebuladb_architecture.pdf | Page: 1]",
        retrieved,
    )
    assert verified_ref["is_valid"] is True
    assert verified_ref["failure_categories"] == []

    wrong_page_prose = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout, found on page 99 of the document. "
        "[Source: nebuladb_architecture.pdf | Page: 1]",
        retrieved,
    )
    assert wrong_page_prose["is_valid"] is False
    assert "unsupported_claim" in wrong_page_prose["failure_categories"]


def test_inline_validator_does_not_bypass_partial_abstention_claims():
    from app.rag.citation_validator import validate_inline_citations

    retrieved = _sample_retrieved_chunks()

    # Pure abstention stays valid without citations.
    pure = validate_inline_citations(
        "The document does not specify the user's date of birth.",
        retrieved,
    )
    assert pure["is_abstention"] is True
    assert pure["is_valid"] is True
    assert pure["requires_citations"] is False

    # Partial abstention (multi-sentence) must still require citations for factual claims.
    multi = validate_inline_citations(
        "The document does not specify the user's date of birth. "
        "NovaTree uses a two-tier LSM-tree layout with 5 nodes.",
        retrieved,
    )
    assert multi["is_abstention"] is False
    assert multi["is_valid"] is False
    assert multi["requires_citations"] is True
    assert "missing_citations" in multi["failure_categories"]

    # Partial abstention (same sentence with conjunction) must also require citations.
    conj = validate_inline_citations(
        "The document does not specify the date of birth, but NovaTree uses a two-tier LSM-tree layout.",
        retrieved,
    )
    assert conj["is_abstention"] is False
    assert conj["is_valid"] is False
    assert "missing_citations" in conj["failure_categories"]

    # Abstention remark + valid cited factual claim passes without dilution.
    cited_ok = validate_inline_citations(
        "The document does not specify the user's date of birth. "
        "NovaTree uses a two-tier LSM-tree layout. [Source: nebuladb_architecture.pdf | Page: 1]",
        retrieved,
    )
    assert cited_ok["is_valid"] is True
    assert cited_ok["valid_citation_count"] == 1

    # Abstention remark + unsupported cited factual claim still fails validation.
    cited_bad = validate_inline_citations(
        "The document does not specify the user's date of birth. "
        "Quantum routers achieve 9000 petabits per second throughput. [Source: nebuladb_architecture.pdf | Page: 1]",
        retrieved,
    )
    assert cited_bad["is_valid"] is False
    assert "unsupported_claim" in cited_bad["failure_categories"]


def test_inline_validator_phase_1_2_regression_cases():
    from app.rag.citation_validator import validate_inline_citations

    retrieved = [
        {
            "text": "NovaTree uses a two-tier LSM-tree layout with 5 nodes. React.js and FastAPI are used.",
            "score": 0.9,
            "metadata": {
                "content_type": "source",
                "source_id": "s1",
                "filename": "doc.pdf",
                "page": 1,
            },
        },
        {
            "text": "Untitled content here.",
            "score": 0.8,
            "metadata": {
                "content_type": "note",
                "note_id": "n-empty",
                "title": "",
            },
        },
    ]

    # 1. Factual claim after the final citation marker.
    tail_bad = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout. [Source: doc.pdf | Page: 1] "
        "Quantum routers hit 9000 petabits in Berlin.",
        retrieved,
    )
    assert tail_bad["is_valid"] is False
    assert tail_bad["is_abstention"] is False
    assert tail_bad["valid_citation_count"] == 1
    assert "unsupported_claim" in tail_bad["failure_categories"]

    # 2. Factual claim joined to an abstention with "and".
    abst_and = validate_inline_citations(
        "The document does not specify DOB and NovaTree uses a two-tier LSM-tree layout.",
        retrieved,
    )
    assert abst_and["is_valid"] is False
    assert abst_and["is_abstention"] is False
    assert "missing_citations" in abst_and["failure_categories"]

    # 3. Comma-separated factual claim following an abstention.
    abst_comma = validate_inline_citations(
        "The document does not specify DOB, NovaTree uses a two-tier LSM-tree layout.",
        retrieved,
    )
    assert abst_comma["is_valid"] is False
    assert abst_comma["is_abstention"] is False
    assert "missing_citations" in abst_comma["failure_categories"]

    # 4. Abstention followed by unsupported numerical claim (same sentence, cited).
    abst_bad_num = validate_inline_citations(
        "The document does not specify ISBN, and system costs 999 dollars monthly. "
        "[Source: doc.pdf | Page: 1]",
        retrieved,
    )
    assert abst_bad_num["is_valid"] is False
    assert abst_bad_num["valid_citation_count"] == 1
    assert "unsupported_claim" in abst_bad_num["failure_categories"]

    # 5. Short factual numerical claim (< MIN_CLAIM_TERMS).
    short_num = validate_inline_citations(
        "Costs 999. [Source: doc.pdf | Page: 1]",
        retrieved,
    )
    assert short_num["is_valid"] is False
    assert short_num["valid_citation_count"] == 1
    assert "unsupported_claim" in short_num["failure_categories"]

    # Supported short numeric claim stays valid.
    short_ok = validate_inline_citations(
        "5 nodes. [Source: doc.pdf | Page: 1]",
        retrieved,
    )
    assert short_ok["is_valid"] is True
    assert short_ok["failure_categories"] == []

    # 6. Polite follow-up instruction after pure abstention stays valid.
    pure_polite = validate_inline_citations(
        "The document does not contain that info. Please upload a relevant document.",
        retrieved,
    )
    assert pure_polite["is_valid"] is True
    assert pure_polite["is_abstention"] is True
    assert pure_polite["failure_categories"] == []

    # 7. Pure abstention listing absent noun phrases joined by "and"/commas stays valid.
    pure_list = validate_inline_citations(
        "The document does not specify the user's name, address, and date of birth.",
        retrieved,
    )
    assert pure_list["is_valid"] is True
    assert pure_list["is_abstention"] is True
    assert pure_list["failure_categories"] == []

    # 8. Mixed valid and invalid markers fail validation with valid_citation_count=1.
    mixed = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout. [Source: doc.pdf | Page: 1] "
        "[Source: fake.pdf | Page: 9]",
        retrieved,
    )
    assert mixed["is_valid"] is False
    assert mixed["valid_citation_count"] == 1
    assert "invalid_source_reference" in mixed["failure_categories"]

    # 9. Numbered and bullet lists with valid citation pass; uncited after abstention fail.
    for list_ok in (
        "1. NovaTree uses a two-tier LSM-tree layout.\n2. React.js and FastAPI are used.\n[Source: doc.pdf | Page: 1]",
        "- NovaTree uses a two-tier LSM-tree layout.\n- React.js and FastAPI are used.\n[Source: doc.pdf | Page: 1]",
    ):
        res = validate_inline_citations(list_ok, retrieved)
        assert res["is_valid"] is True
        assert res["failure_categories"] == []

    for list_bad in (
        "The document does not specify DOB.\n1. NovaTree uses LSM-tree.\n2. FastAPI builds APIs.",
        "The document does not specify DOB.\n- NovaTree uses LSM-tree\n- FastAPI builds APIs",
    ):
        res = validate_inline_citations(list_bad, retrieved)
        assert res["is_valid"] is False
        assert res["is_abstention"] is False
        assert "missing_citations" in res["failure_categories"]

    # 10. Multiple factual claims in one sentence with an ungrounded number fail.
    multi_sent = validate_inline_citations(
        "NovaTree uses a two-tier LSM-tree layout, and it costs 999 dollars monthly. "
        "[Source: doc.pdf | Page: 1]",
        retrieved,
    )
    assert multi_sent["is_valid"] is False
    assert "unsupported_claim" in multi_sent["failure_categories"]

    # 11. Empty note title metadata rejects wrong cited note title.
    empty_title_bad = validate_inline_citations(
        "Untitled content here. [Note: Wrong Title | Note ID: n-empty]",
        retrieved,
    )
    assert empty_title_bad["is_valid"] is False
    assert "mismatched_source" in empty_title_bad["failure_categories"]


def test_evidence_ledger_quote_verification_rules():
    from app.rag.context_builder import ContextBuilder
    from app.rag.evidence_ledger import EvidenceLedger, verify_quote_in_ledger

    chunks = [
        {
            "text": "NovaTree uses a   two-tier\nLSM-tree layout with 5 nodes.",
            "metadata": {
                "content_type": "source",
                "source_id": "src-1",
                "filename": "nebula.pdf",
                "page": 1,
                "chunk_index": 0,
            },
        },
        {
            "text": "Compaction threshold defaults to 128 MB per shard.",
            "metadata": {
                "content_type": "source",
                "source_id": "src-1",
                "filename": "nebula.pdf",
                "page": 1,
                "chunk_index": 1,
            },
        },
    ]
    _, ledger = ContextBuilder().build_context_with_ledger(chunks)
    ledger_with_dropped = EvidenceLedger(
        chunks=(ledger.chunks[0],),
        truncated_refs=(),
        dropped_refs=("C2",),
    )

    # Exact quote, whitespace-normalized quote, case-insensitive quote
    assert verify_quote_in_ledger("C1", "LSM-tree layout with 5 nodes.", ledger) is True
    assert verify_quote_in_ledger("C1", "two-tier LSM-tree layout", ledger) is True
    assert verify_quote_in_ledger("C1", "novatree uses a two-tier lsm-tree", ledger) is True
    # Short quote allowed (no arbitrary min length)
    assert verify_quote_in_ledger("C1", "5", ledger) is True
    # Fabricated quote rejected
    assert verify_quote_in_ledger("C1", "quantum routers hit 9000", ledger) is False
    # Same-page wrong-chunk quote rejected (never falls back to C2)
    assert verify_quote_in_ledger("C1", "128 MB per shard", ledger) is False
    # Unknown and dropped references rejected
    assert verify_quote_in_ledger("C99", "NovaTree", ledger) is False
    assert verify_quote_in_ledger("C2", "128 MB per shard", ledger_with_dropped) is False


def test_inline_validator_same_page_wrong_chunk_and_cross_source_isolation():
    from app.rag.citation_validator import validate_inline_citations
    from app.rag.context_builder import ContextBuilder
    from app.rag.evidence_ledger import EvidenceLedger

    same_page_chunks = [
        {
            "text": "Alpha engine uses 5 nodes for quorum.",
            "metadata": {
                "content_type": "source",
                "source_id": "src-1",
                "filename": "nebula.pdf",
                "page": 1,
                "chunk_index": 0,
            },
        },
        {
            "text": "Beta engine enforces 128 MB compaction limit.",
            "metadata": {
                "content_type": "source",
                "source_id": "src-1",
                "filename": "nebula.pdf",
                "page": 1,
                "chunk_index": 1,
            },
        },
    ]
    _, ledger = ContextBuilder().build_context_with_ledger(same_page_chunks)

    # Explicit [Chunk: C1] matches only C1, not sibling C2 on the same page.
    ok_c1 = validate_inline_citations(
        "Alpha engine uses 5 nodes for quorum. [Chunk: C1]",
        same_page_chunks,
        ledger=ledger,
    )
    assert ok_c1["is_valid"] is True

    wrong_chunk = validate_inline_citations(
        "Beta engine enforces 128 MB compaction limit. [Chunk: C1]",
        same_page_chunks,
        ledger=ledger,
    )
    assert wrong_chunk["is_valid"] is False
    assert "unsupported_claim" in wrong_chunk["failure_categories"]

    # Unknown and dropped chunk refs fail validation.
    unknown_ref = validate_inline_citations(
        "Alpha engine uses 5 nodes. [Chunk: C99]",
        same_page_chunks,
        ledger=ledger,
    )
    assert unknown_ref["is_valid"] is False
    assert "invalid_source_reference" in unknown_ref["failure_categories"]

    dropped_ledger = EvidenceLedger(
        chunks=(ledger.chunks[0],),
        truncated_refs=(),
        dropped_refs=("C2",),
    )
    dropped_ref = validate_inline_citations(
        "Beta engine enforces 128 MB compaction limit. [Chunk: C2]",
        same_page_chunks,
        ledger=dropped_ledger,
    )
    assert dropped_ref["is_valid"] is False
    assert "invalid_source_reference" in dropped_ref["failure_categories"]

    # Cross-source isolation: same filename & page from two different source_ids must not merge.
    cross_source_chunks = [
        {
            "text": "Doc A uses 11 workers.",
            "metadata": {"source_id": "src-a", "filename": "shared.pdf", "page": 1},
        },
        {
            "text": "Doc B uses 99 workers.",
            "metadata": {"source_id": "src-b", "filename": "shared.pdf", "page": 1},
        },
    ]
    _, cross_ledger = ContextBuilder().build_context_with_ledger(cross_source_chunks)
    ambiguous = validate_inline_citations(
        "Doc A uses 11 workers. [Source: shared.pdf | Page: 1]",
        cross_source_chunks,
        ledger=cross_ledger,
    )
    assert ambiguous["is_valid"] is False
    assert "mismatched_source" in ambiguous["failure_categories"]

    # Unambiguous Source ID marker still works with ledger.
    unambiguous = validate_inline_citations(
        "Doc A uses 11 workers. [Source ID: src-a | Page: 1]",
        cross_source_chunks,
        ledger=cross_ledger,
    )
    assert unambiguous["is_valid"] is True

    # Without ledger, legacy chunk lookup behavior remains intact.
    legacy = validate_inline_citations(
        "Beta engine enforces 128 MB compaction limit. [Source: nebula.pdf | Page: 1]",
        same_page_chunks,
    )
    assert legacy["is_valid"] is True

    # Explicit chunk ref without ledger fails closed.
    no_ledger_chunk = validate_inline_citations(
        "Alpha engine uses 5 nodes. [Chunk: C1]",
        same_page_chunks,
    )
    assert no_ledger_chunk["is_valid"] is False
    assert "invalid_source_reference" in no_ledger_chunk["failure_categories"]


def test_ledger_cross_source_isolation_missing_source_id_matrix():
    from app.rag.citation_validator import validate_inline_citations
    from app.rag.context_builder import ContextBuilder

    builder = ContextBuilder()
    cases = [
        # 1. Valid source_id + missing source_id on same filename/page -> fail closed
        (
            [
                {"text": "Doc A uses 11 workers.", "metadata": {"source_id": "src-a", "filename": "shared.pdf", "page": 1}},
                {"text": "Doc B uses 99 workers.", "metadata": {"filename": "shared.pdf", "page": 1}},
            ],
            False,
            "mismatched_source",
        ),
        # 2. Two missing source_ids on same filename/page -> fail closed
        (
            [
                {"text": "Doc A uses 11 workers.", "metadata": {"filename": "shared.pdf", "page": 1}},
                {"text": "Doc B uses 99 workers.", "metadata": {"filename": "shared.pdf", "page": 1}},
            ],
            False,
            "mismatched_source",
        ),
        # 3. Two distinct valid source_ids on same filename/page -> fail closed
        (
            [
                {"text": "Doc A uses 11 workers.", "metadata": {"source_id": "src-a", "filename": "shared.pdf", "page": 1}},
                {"text": "Doc B uses 99 workers.", "metadata": {"source_id": "src-b", "filename": "shared.pdf", "page": 1}},
            ],
            False,
            "mismatched_source",
        ),
        # 4. Two chunks from the same valid source_id on same filename/page -> allowed
        (
            [
                {"text": "Doc A uses 11 workers.", "metadata": {"source_id": "src-a", "filename": "shared.pdf", "page": 1, "chunk_index": 0}},
                {"text": "Doc A also runs 22 queues.", "metadata": {"source_id": "src-a", "filename": "shared.pdf", "page": 1, "chunk_index": 1}},
            ],
            True,
            None,
        ),
    ]

    for chunks, expected_valid, expected_cat in cases:
        _, ledger = builder.build_context_with_ledger(chunks)
        res = validate_inline_citations(
            "Doc A uses 11 workers. [Source: shared.pdf | Page: 1]",
            chunks,
            ledger=ledger,
        )
        assert res["is_valid"] is expected_valid
        if expected_cat is None:
            assert res["failure_categories"] == []
        else:
            assert expected_cat in res["failure_categories"]

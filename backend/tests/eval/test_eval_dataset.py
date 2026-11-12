"""Validation tests for the Day 17 golden evaluation dataset."""

from uuid import UUID

from tests.eval.conftest import (
    EvalEnvironment,
    load_eval_dataset,
    map_dataset_to_fixture_ids,
)
from tests.eval.corpus import CORPUS_NOTES, CORPUS_SOURCES


def test_dataset_size_and_question_id_uniqueness():
    """Dataset must contain between 15 and 20 questions with unique question IDs."""
    data = load_eval_dataset()
    questions = data.get("questions", [])

    assert 15 <= len(questions) <= 20, f"Expected 15-20 questions, got {len(questions)}"

    question_ids = [q["question_id"] for q in questions]
    assert len(question_ids) == len(set(question_ids)), "Question IDs must be unique"


def test_required_fields_and_types():
    """Each question must include all mandatory fields with correct types."""
    data = load_eval_dataset()
    questions = data["questions"]

    required_fields = {
        "question_id": str,
        "category": str,
        "notebook_key": str,
        "question": str,
        "expected_chunks": list,
        "answerable": bool,
    }

    for question in questions:
        for field_name, field_type in required_fields.items():
            assert field_name in question, f"Missing {field_name} in {question}"
            assert isinstance(
                question[field_name], field_type
            ), f"Field {field_name} must be {field_type} in {question['question_id']}"

        assert len(question["question"].strip()) > 0


def test_question_distribution_and_unanswerable_count():
    """Must cover diverse question categories and include at least 3 unanswerable questions."""
    data = load_eval_dataset()
    questions = data["questions"]

    categories = {q["category"] for q in questions}
    expected_categories = {
        "direct_factual",
        "multiple_chunks",
        "multiple_pdf_pages",
        "note_only",
        "mixed_pdf_and_note",
        "multiple_relevant_chunks",
        "unanswerable",
    }
    assert expected_categories.issubset(categories), f"Missing categories: {expected_categories - categories}"

    unanswerable = [q for q in questions if not q["answerable"]]
    assert len(unanswerable) >= 3, f"Expected at least 3 unanswerable questions, got {len(unanswerable)}"

    for q in unanswerable:
        assert q["category"] == "unanswerable"
        assert len(q["expected_chunks"]) == 0


def test_expected_chunks_reference_valid_corpus_keys():
    """All logical source and note keys in expected_chunks must exist in corpus."""
    data = load_eval_dataset()
    questions = data["questions"]

    for question in questions:
        if not question["answerable"]:
            continue

        assert len(question["expected_chunks"]) > 0, (
            f"Answerable question {question['question_id']} must have expected_chunks"
        )

        for chunk in question["expected_chunks"]:
            assert "source_key" in chunk or "note_key" in chunk, (
                f"Chunk in {question['question_id']} missing source_key or note_key"
            )
            assert "chunk_index" in chunk, f"Chunk missing chunk_index in {question['question_id']}"
            assert isinstance(chunk["chunk_index"], int) and chunk["chunk_index"] >= 0

            if "source_key" in chunk:
                source_key = chunk["source_key"]
                assert source_key in CORPUS_SOURCES, f"Unknown source_key: {source_key}"
                assert "page" in chunk, f"PDF chunk missing page in {question['question_id']}"
                assert isinstance(chunk["page"], int) and chunk["page"] >= 1

                # Verify page and chunk_index exist in source definition
                valid_pages = {page for page, _ in CORPUS_SOURCES[source_key]["page_chunks"]}
                assert chunk["page"] in valid_pages, (
                    f"Page {chunk['page']} not in source {source_key}"
                )
                assert chunk["chunk_index"] < len(CORPUS_SOURCES[source_key]["page_chunks"]), (
                    f"chunk_index {chunk['chunk_index']} out of range for {source_key}"
                )

            if "note_key" in chunk:
                note_key = chunk["note_key"]
                assert note_key in CORPUS_NOTES, f"Unknown note_key: {note_key}"


def test_dataset_maps_to_runtime_fixture_ids(eval_corpus_env: EvalEnvironment):
    """Dataset logical keys must successfully resolve to runtime database UUIDs."""
    dataset = load_eval_dataset()
    mapped_questions = map_dataset_to_fixture_ids(dataset, eval_corpus_env)

    assert len(mapped_questions) == len(dataset["questions"])

    for question in mapped_questions:
        if not question["answerable"]:
            continue

        for chunk in question["expected_chunks"]:
            if "source_key" in chunk:
                assert "source_id" in chunk, f"source_id not resolved in {question['question_id']}"
                # Must be a valid UUID string
                UUID(chunk["source_id"])
            if "note_key" in chunk:
                assert "note_id" in chunk, f"note_id not resolved in {question['question_id']}"
                UUID(chunk["note_id"])

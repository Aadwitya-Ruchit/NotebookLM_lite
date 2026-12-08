from unittest.mock import patch
from uuid import uuid4

import pytest

from app.core.config import settings
from app.models.note import Note
from app.rag.embedding_service import get_embedding_service
from app.rag.vector_store import VectorStore
from app.services.note_service import NoteService


def register_and_login(client, email: str) -> str:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "password123",
        },
    )

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "password123",
        },
    )

    assert response.status_code == 200
    return response.json()["access_token"]


def create_notebook(client, token: str, title: str = "Test Notebook") -> str:
    response = client.post(
        "/api/v1/notebooks",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": title},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_create_and_get_note(client):
    token = register_and_login(client, "author@example.com")
    notebook_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    create_res = client.post(
        f"/api/v1/notebooks/{notebook_id}/notes",
        headers=headers,
        json={
            "title": "FastAPI Basics",
            "content": "FastAPI is a modern Python web framework based on Starlette and Pydantic.",
        },
    )
    assert create_res.status_code == 201
    note_data = create_res.json()
    assert note_data["title"] == "FastAPI Basics"
    assert note_data["notebook_id"] == notebook_id
    note_id = note_data["id"]

    # Get note via /notes/{id}
    get_res1 = client.get(f"/api/v1/notes/{note_id}", headers=headers)
    assert get_res1.status_code == 200
    assert get_res1.json()["id"] == note_id

    # Get note via /notebooks/{notebook_id}/notes/{id}
    get_res2 = client.get(
        f"/api/v1/notebooks/{notebook_id}/notes/{note_id}",
        headers=headers,
    )
    assert get_res2.status_code == 200
    assert get_res2.json()["id"] == note_id


def test_list_notes_isolated_to_notebook(client):
    token = register_and_login(client, "multi_nb@example.com")
    nb1_id = create_notebook(client, token, "Notebook 1")
    nb2_id = create_notebook(client, token, "Notebook 2")
    headers = {"Authorization": f"Bearer {token}"}

    client.post(
        f"/api/v1/notebooks/{nb1_id}/notes",
        headers=headers,
        json={"title": "Note in NB1", "content": "Content for notebook 1"},
    )
    client.post(
        f"/api/v1/notebooks/{nb2_id}/notes",
        headers=headers,
        json={"title": "Note in NB2", "content": "Content for notebook 2"},
    )

    list1 = client.get(f"/api/v1/notebooks/{nb1_id}/notes", headers=headers)
    assert list1.status_code == 200
    notes1 = list1.json()
    assert len(notes1) == 1
    assert notes1[0]["title"] == "Note in NB1"

    list2 = client.get(f"/api/v1/notebooks/{nb2_id}/notes", headers=headers)
    assert list2.status_code == 200
    notes2 = list2.json()
    assert len(notes2) == 1
    assert notes2[0]["title"] == "Note in NB2"


def test_update_and_delete_note(client):
    token = register_and_login(client, "updater@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    create_res = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "Original Title", "content": "Original Content"},
    )
    note_id = create_res.json()["id"]

    # Update note
    patch_res = client.patch(
        f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
        headers=headers,
        json={"title": "Updated Title"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "Updated Title"
    assert patch_res.json()["content"] == "Original Content"

    # Delete note
    del_res = client.delete(
        f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
        headers=headers,
    )
    assert del_res.status_code == 204

    # Verify 404 after delete
    get_res = client.get(f"/api/v1/notes/{note_id}", headers=headers)
    assert get_res.status_code == 404


def test_cross_user_isolation(client):
    token_a = register_and_login(client, "user_a@example.com")
    token_b = register_and_login(client, "user_b@example.com")
    nb_a = create_notebook(client, token_a)

    create_res = client.post(
        f"/api/v1/notebooks/{nb_a}/notes",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"title": "User A Private Note", "content": "Confidential"},
    )
    note_id = create_res.json()["id"]

    # User B cannot read User A's note
    res_get = client.get(
        f"/api/v1/notes/{note_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_get.status_code == 404

    # User B cannot patch User A's note
    res_patch = client.patch(
        f"/api/v1/notes/{note_id}",
        headers={"Authorization": f"Bearer {token_b}"},
        json={"title": "Hacked Title"},
    )
    assert res_patch.status_code == 404

    # User B cannot delete User A's note
    res_del = client.delete(
        f"/api/v1/notes/{note_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_del.status_code == 404


def test_create_note_cleans_up_on_qdrant_failure(client, db):
    token = register_and_login(client, "failure_user@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    with patch.object(
        VectorStore,
        "upsert_chunks",
        side_effect=RuntimeError("Qdrant unavailable"),
    ):
        res = client.post(
            f"/api/v1/notebooks/{nb_id}/notes",
            headers=headers,
            json={"title": "Failed Note", "content": "Should be cleaned up"},
        )
        assert res.status_code == 503

    # Ensure no database record was orphaned
    notes = db.query(Note).filter(Note.title == "Failed Note").all()
    assert len(notes) == 0


def test_delete_note_fails_safely_when_qdrant_fails(client, db):
    token = register_and_login(client, "qdrant_del_fail@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    create_res = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "Persistent Note", "content": "Must stay if cleanup fails"},
    )
    note_id = create_res.json()["id"]

    with patch.object(
        VectorStore,
        "delete_note_chunks",
        side_effect=RuntimeError("Qdrant delete error"),
    ):
        del_res = client.delete(
            f"/api/v1/notes/{note_id}",
            headers=headers,
        )
        assert del_res.status_code == 503

    # Note must still exist in DB
    note = db.query(Note).filter(Note.id == note_id).first()
    assert note is not None


def test_whitespace_only_note_rejected_with_422_and_null_partial_update_ignored(client):
    token = register_and_login(client, "whitespace_user@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    # Whitespace-only title or content rejected on create
    res_blank_title = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "   ", "content": "Valid content"},
    )
    assert res_blank_title.status_code == 422

    res_blank_content = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "Valid Title", "content": "\n\t  "},
    )
    assert res_blank_content.status_code == 422

    # Valid trimmed create
    created = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "  Trimmed Title  ", "content": "  Initial Body  "},
    )
    assert created.status_code == 201
    note = created.json()
    assert note["title"] == "Trimmed Title"
    assert note["content"] == "Initial Body"
    note_id = note["id"]

    # Whitespace-only patch rejected
    patch_blank = client.patch(
        f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
        headers=headers,
        json={"title": "   "},
    )
    assert patch_blank.status_code == 422

    # Explicit null fields are ignored in partial update and no-op skips re-indexing
    with patch.object(NoteService, "_prepare_note_vectors") as prep_mock:
        noop_res = client.patch(
            f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
            headers=headers,
            json={"title": None, "content": None},
        )
        assert noop_res.status_code == 200
        prep_mock.assert_not_called()

    partial_res = client.patch(
        f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
        headers=headers,
        json={"title": None, "content": "Updated Body"},
    )
    assert partial_res.status_code == 200
    assert partial_res.json()["title"] == "Trimmed Title"
    assert partial_res.json()["content"] == "Updated Body"


def test_notes_pagination_skip_and_limit(client):
    token = register_and_login(client, "paginated_notes@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    created_ids = []
    for i in range(5):
        res = client.post(
            f"/api/v1/notebooks/{nb_id}/notes",
            headers=headers,
            json={"title": f"Note {i}", "content": f"Content {i}"},
        )
        assert res.status_code == 201
        created_ids.append(res.json()["id"])

    all_res = client.get(f"/api/v1/notebooks/{nb_id}/notes", headers=headers)
    assert all_res.status_code == 200
    assert len(all_res.json()) == 5

    page1 = client.get(f"/api/v1/notebooks/{nb_id}/notes?skip=0&limit=2", headers=headers)
    page2 = client.get(f"/api/v1/notebooks/{nb_id}/notes?skip=2&limit=2", headers=headers)
    page3 = client.get(f"/api/v1/notebooks/{nb_id}/notes?skip=4&limit=2", headers=headers)

    assert page1.status_code == 200 and len(page1.json()) == 2
    assert page2.status_code == 200 and len(page2.json()) == 2
    assert page3.status_code == 200 and len(page3.json()) == 1

    paged_ids = [n["id"] for n in page1.json() + page2.json() + page3.json()]
    assert len(set(paged_ids)) == 5
    assert set(paged_ids) == set(created_ids)

    bad_skip = client.get(f"/api/v1/notebooks/{nb_id}/notes?skip=-1", headers=headers)
    assert bad_skip.status_code == 422
    bad_limit = client.get(f"/api/v1/notebooks/{nb_id}/notes?limit=101", headers=headers)
    assert bad_limit.status_code == 422


def test_same_user_cross_notebook_note_access_returns_404(client):
    token = register_and_login(client, "same_user_nb_scope@example.com")
    nb1 = create_notebook(client, token, "Notebook One")
    nb2 = create_notebook(client, token, "Notebook Two")
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        f"/api/v1/notebooks/{nb1}/notes",
        headers=headers,
        json={"title": "NB1 Note", "content": "Belongs only to notebook 1"},
    )
    assert created.status_code == 201
    note_id = created.json()["id"]

    # Accessing nb1's note through nb2's nested route returns 404 across GET/PATCH/DELETE
    assert (
        client.get(f"/api/v1/notebooks/{nb2}/notes/{note_id}", headers=headers).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/notebooks/{nb2}/notes/{note_id}",
            headers=headers,
            json={"title": "Cross-NB Edit"},
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/v1/notebooks/{nb2}/notes/{note_id}", headers=headers).status_code
        == 404
    )

    # Note remains intact inside nb1
    still_there = client.get(f"/api/v1/notebooks/{nb1}/notes/{note_id}", headers=headers)
    assert still_there.status_code == 200
    assert still_there.json()["title"] == "NB1 Note"


def test_update_note_preserves_db_and_vectors_on_embedding_failure(client, db):
    token = register_and_login(client, "embed_fail_update@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "Stable Note", "content": "Existing indexed knowledge"},
    )
    assert created.status_code == 201
    note_data = created.json()
    note_id = note_data["id"]

    embedding_service = get_embedding_service()
    query_vec = embedding_service.embed_query("Existing indexed knowledge")

    with (
        patch.object(embedding_service, "embed_texts", side_effect=RuntimeError("Embedding error")),
        patch.object(VectorStore, "delete_note_chunks") as delete_spy,
    ):
        res = client.patch(
            f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
            headers=headers,
            json={"title": "Broken Update", "content": "Should not overwrite"},
        )
        assert res.status_code == 503
        delete_spy.assert_not_called()

    # DB row and Qdrant vectors remain intact
    db.expire_all()
    note_row = db.query(Note).filter(Note.id == note_id).first()
    assert note_row is not None
    assert note_row.title == "Stable Note"
    assert note_row.content == "Existing indexed knowledge"

    store = VectorStore(url=settings.QDRANT_URL)
    try:
        hits = store.search(
            query_vector=query_vec,
            user_id=note_row.user_id,
            notebook_id=note_row.notebook_id,
            limit=5,
        )
        assert len(hits) >= 1
        assert hits[0].payload["note_id"] == str(note_id)
        assert hits[0].payload["title"] == "Stable Note"
    finally:
        store.close()


def test_update_note_compensates_db_and_vectors_on_qdrant_upsert_failure(client, db):
    token = register_and_login(client, "upsert_fail_update@example.com")
    nb_id = create_notebook(client, token)
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        f"/api/v1/notebooks/{nb_id}/notes",
        headers=headers,
        json={"title": "Compensate Title", "content": "Original compensating content"},
    )
    assert created.status_code == 201
    note_data = created.json()
    note_id = note_data["id"]

    original_upsert = VectorStore.upsert_chunks
    calls = {"count": 0}

    def fail_first_upsert(self, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("Transient Qdrant upsert outage")
        return original_upsert(self, **kwargs)

    with patch.object(VectorStore, "upsert_chunks", autospec=True, side_effect=fail_first_upsert):
        res = client.patch(
            f"/api/v1/notebooks/{nb_id}/notes/{note_id}",
            headers=headers,
            json={"title": "New Unsaved Title", "content": "New unsaved content"},
        )
        assert res.status_code == 503

    assert calls["count"] == 2

    db.expire_all()
    note_row = db.query(Note).filter(Note.id == note_id).first()
    assert note_row is not None
    assert note_row.title == "Compensate Title"
    assert note_row.content == "Original compensating content"

    query_vec = get_embedding_service().embed_query("Original compensating content")
    store = VectorStore(url=settings.QDRANT_URL)
    try:
        hits = store.search(
            query_vector=query_vec,
            user_id=note_row.user_id,
            notebook_id=note_row.notebook_id,
            limit=5,
        )
        assert len(hits) >= 1
        assert hits[0].payload["title"] == "Compensate Title"
    finally:
        store.close()

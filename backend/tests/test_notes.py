from unittest.mock import patch
from uuid import uuid4

import pytest

from app.models.note import Note
from app.rag.vector_store import VectorStore
from app.core.config import settings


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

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


def test_create_and_list_notebooks(client):
    token = register_and_login(client, "alice@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    create_response = client.post(
        "/api/v1/notebooks",
        headers=headers,
        json={
            "title": "DSA Notes",
            "description": "Coding interview preparation",
        },
    )

    assert create_response.status_code == 201
    notebook = create_response.json()

    assert notebook["title"] == "DSA Notes"
    assert notebook["description"] == "Coding interview preparation"
    assert "id" in notebook
    assert "user_id" in notebook

    list_response = client.get(
        "/api/v1/notebooks",
        headers=headers,
    )

    assert list_response.status_code == 200
    notebooks = list_response.json()

    assert len(notebooks) == 1
    assert notebooks[0]["id"] == notebook["id"]


def test_update_and_delete_notebook(client):
    token = register_and_login(client, "bob@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    create_response = client.post(
        "/api/v1/notebooks",
        headers=headers,
        json={
            "title": "Old Title",
            "description": "Keep this description",
        },
    )

    assert create_response.status_code == 201
    notebook_id = create_response.json()["id"]

    update_response = client.patch(
        f"/api/v1/notebooks/{notebook_id}",
        headers=headers,
        json={"title": "New Title"},
    )

    assert update_response.status_code == 200
    updated_notebook = update_response.json()

    assert updated_notebook["title"] == "New Title"
    assert updated_notebook["description"] == "Keep this description"

    delete_response = client.delete(
        f"/api/v1/notebooks/{notebook_id}",
        headers=headers,
    )

    assert delete_response.status_code == 204

    get_response = client.get(
        f"/api/v1/notebooks/{notebook_id}",
        headers=headers,
    )

    assert get_response.status_code == 404


def test_users_cannot_access_each_others_notebooks(client):
    token_a = register_and_login(client, "alice_security@example.com")
    token_b = register_and_login(client, "bob_security@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates a notebook.
    response_a = client.post(
        "/api/v1/notebooks",
        headers=headers_a,
        json={
            "title": "Alice's Notebook",
            "description": "Private A",
        },
    )

    assert response_a.status_code == 201
    notebook_a_id = response_a.json()["id"]

    # User B creates a notebook.
    response_b = client.post(
        "/api/v1/notebooks",
        headers=headers_b,
        json={
            "title": "Bob's Notebook",
            "description": "Private B",
        },
    )

    assert response_b.status_code == 201
    notebook_b_id = response_b.json()["id"]

    # Each user should see only their own notebook.
    list_a = client.get("/api/v1/notebooks", headers=headers_a)
    list_b = client.get("/api/v1/notebooks", headers=headers_b)

    assert [n["id"] for n in list_a.json()] == [notebook_a_id]
    assert [n["id"] for n in list_b.json()] == [notebook_b_id]

    # User A tries to create a notebook assigned to User B.
    attempt_response = client.post(
        "/api/v1/notebooks",
        headers=headers_a,
        json={
            "title": "Attempted Assignment",
            "description": "Should still belong to A",
            "user_id": response_b.json()["user_id"],
        },
    )

    assert attempt_response.status_code == 201
    assert attempt_response.json()["user_id"] == response_a.json()["user_id"]
    assert attempt_response.json()["user_id"] != response_b.json()["user_id"]

    # User A must not read, update, or delete User B's notebook.
    get_response = client.get(
        f"/api/v1/notebooks/{notebook_b_id}",
        headers=headers_a,
    )
    assert get_response.status_code == 404

    patch_response = client.patch(
        f"/api/v1/notebooks/{notebook_b_id}",
        headers=headers_a,
        json={"title": "Hacked title"},
    )
    assert patch_response.status_code == 404

    delete_response = client.delete(
        f"/api/v1/notebooks/{notebook_b_id}",
        headers=headers_a,
    )
    assert delete_response.status_code == 404

    # Verify User B's notebook still exists and is unchanged.
    verify_response = client.get(
        f"/api/v1/notebooks/{notebook_b_id}",
        headers=headers_b,
    )
    assert verify_response.status_code == 200
    assert verify_response.json()["title"] == "Bob's Notebook"


def test_delete_notebook_removes_source_files_and_vectors(
    client, tmp_path, monkeypatch
):
    from app.services import source_service, notebook_service

    calls = {}

    class FakeVectorStore:
        def __init__(self, url):
            calls["url"] = url

        def delete_notebook_chunks(self, *, user_id, notebook_id):
            calls["ownership"] = {
                "user_id": user_id,
                "notebook_id": notebook_id,
            }

        def close(self):
            calls["closed"] = True

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(notebook_service, "VectorStore", FakeVectorStore)

    token = register_and_login(client, "delete_cascade_test@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    notebook_response = client.post(
        "/api/v1/notebooks",
        headers=headers,
        json={"title": "Cascade Notebook"},
    )
    assert notebook_response.status_code == 201
    notebook_id = notebook_response.json()["id"]

    upload_1 = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={"file": ("doc1.pdf", b"%PDF-1.4\nDoc 1", "application/pdf")},
    )
    assert upload_1.status_code == 202
    source_1_id = upload_1.json()["id"]
    file_1_path = tmp_path / f"{source_1_id}.pdf"
    assert file_1_path.exists()

    upload_2 = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={"file": ("doc2.pdf", b"%PDF-1.4\nDoc 2", "application/pdf")},
    )
    assert upload_2.status_code == 202
    source_2_id = upload_2.json()["id"]
    file_2_path = tmp_path / f"{source_2_id}.pdf"
    assert file_2_path.exists()

    delete_response = client.delete(
        f"/api/v1/notebooks/{notebook_id}",
        headers=headers,
    )
    assert delete_response.status_code == 204

    get_response = client.get(
        f"/api/v1/notebooks/{notebook_id}",
        headers=headers,
    )
    assert get_response.status_code == 404

    assert not file_1_path.exists()
    assert not file_2_path.exists()

    assert str(calls["ownership"]["notebook_id"]) == str(notebook_id)
    assert calls["closed"] is True


def test_delete_notebook_partial_failure_restores_files_and_retains_data(
    client, tmp_path, monkeypatch
):
    from app.services import source_service, notebook_service

    class FailingVectorStore:
        def __init__(self, url):
            pass

        def delete_notebook_chunks(self, *, user_id, notebook_id):
            raise RuntimeError("Qdrant connection timed out")

        def close(self):
            pass

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(notebook_service, "VectorStore", FailingVectorStore)

    token = register_and_login(client, "failure_rollback@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    notebook_response = client.post(
        "/api/v1/notebooks",
        headers=headers,
        json={"title": "Rollback Notebook"},
    )
    assert notebook_response.status_code == 201
    notebook_id = notebook_response.json()["id"]

    upload = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={"file": ("important.pdf", b"%PDF-1.4\nImportant doc", "application/pdf")},
    )
    assert upload.status_code == 202
    source_id = upload.json()["id"]
    file_path = tmp_path / f"{source_id}.pdf"
    assert file_path.exists()

    import pytest

    with pytest.raises(RuntimeError, match="Qdrant connection timed out"):
        client.delete(
            f"/api/v1/notebooks/{notebook_id}",
            headers=headers,
        )

    assert file_path.exists()

    get_response = client.get(
        f"/api/v1/notebooks/{notebook_id}",
        headers=headers,
    )
    assert get_response.status_code == 200
    assert get_response.json()["title"] == "Rollback Notebook"

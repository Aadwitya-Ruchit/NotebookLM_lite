
from pathlib import Path

from tests.test_notebooks import register_and_login


def create_notebook(client, headers):
    response = client.post(
        "/api/v1/notebooks",
        headers=headers,
        json={
            "title": "Test Notebook",
            "description": "Source testing",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_upload_and_list_pdf_source(client, tmp_path, monkeypatch):
    from app.services import source_service

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)

    token = register_and_login(client, "source_test@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    pdf_content = b"%PDF-1.4\nTest PDF content"

    upload_response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "test.pdf",
                pdf_content,
                "application/pdf",
            )
        },
    )

    assert upload_response.status_code == 202

    source = upload_response.json()
    assert source["filename"] == "test.pdf"
    assert source["file_size"] == len(pdf_content)
    assert source["file_type"] == "pdf"
    assert source["status"] == "PROCESSING"
    assert Path(tmp_path, f'{source["id"]}.pdf').exists()

    list_response = client.get(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
    )

    assert list_response.status_code == 200
    sources = list_response.json()
    assert len(sources) == 1
    assert sources[0]["id"] == source["id"]


def test_reject_non_pdf_upload(client):
    token = register_and_login(client, "invalid_source@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "notes.txt",
                b"Some text",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Only PDF files are allowed"


def test_users_cannot_list_other_users_sources(client):
    token_a = register_and_login(client, "source_a@example.com")
    token_b = register_and_login(client, "source_b@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    notebook_id = create_notebook(client, headers_a)

    response = client.get(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers_b,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Notebook not found"


def test_delete_source_removes_database_record_and_pdf(
    client, tmp_path, monkeypatch
):
    from app.services import source_service

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)

    token = register_and_login(client, "delete_source@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    pdf_content = b"%PDF-1.4\nTest PDF content"

    upload_response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "delete_me.pdf",
                pdf_content,
                "application/pdf",
            )
        },
    )

    assert upload_response.status_code == 202
    source = upload_response.json()
    pdf_path = tmp_path / f'{source["id"]}.pdf'
    assert pdf_path.exists()

    delete_response = client.delete(
        f'/api/v1/notebooks/{notebook_id}/sources/{source["id"]}',
        headers=headers,
    )

    assert delete_response.status_code == 204
    assert not pdf_path.exists()

    list_response = client.get(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
    )

    assert list_response.status_code == 200
    assert all(item["id"] != source["id"] for item in list_response.json())


def test_reject_invalid_pdf_signature(client):
    token = register_and_login(client, "invalid_signature@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "fake.pdf",
                b"This is not a PDF",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded file is not a valid PDF"


def test_reject_empty_pdf(client):
    token = register_and_login(client, "empty_pdf@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "empty.pdf",
                b"",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded file is empty"


def test_users_cannot_delete_other_users_sources(
    client, tmp_path, monkeypatch
):
    from app.services import source_service

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)

    token_a = register_and_login(client, "delete_owner@example.com")
    token_b = register_and_login(client, "delete_other@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    notebook_id = create_notebook(client, headers_a)

    upload_response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers_a,
        files={
            "file": (
                "private.pdf",
                b"%PDF-1.4\nPrivate document",
                "application/pdf",
            )
        },
    )

    assert upload_response.status_code == 202
    source = upload_response.json()
    pdf_path = tmp_path / f'{source["id"]}.pdf'
    assert pdf_path.exists()

    delete_response = client.delete(
        f'/api/v1/notebooks/{notebook_id}/sources/{source["id"]}',
        headers=headers_b,
    )

    assert delete_response.status_code == 404
    assert pdf_path.exists()

    list_response = client.get(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers_a,
    )

    assert list_response.status_code == 200
    assert any(
        item["id"] == source["id"]
        for item in list_response.json()
    )


def test_reject_oversized_pdf(client):
    from app.services.source_service import MAX_FILE_SIZE

    token = register_and_login(client, "oversized_pdf@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    oversized_content = b"%PDF-1.4\n" + b"A" * MAX_FILE_SIZE

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "oversized.pdf",
                oversized_content,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "PDF must be 10 MB or smaller"


def test_delete_source_removes_owned_qdrant_vectors(
    client, tmp_path, monkeypatch
):
    from app.services import source_service

    calls = {}

    class FakeVectorStore:
        def __init__(self, url):
            calls["url"] = url

        def delete_source_chunks(
            self, *, user_id, notebook_id, source_id
        ):
            calls["ownership"] = {
                "user_id": user_id,
                "notebook_id": notebook_id,
                "source_id": source_id,
            }

        def close(self):
            calls["closed"] = True

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(source_service, "VectorStore", FakeVectorStore)

    token = register_and_login(
        client, "qdrant_delete_test@example.com"
    )
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    upload_response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "delete_test.pdf",
                b"%PDF-1.4\nTest content",
                "application/pdf",
            )
        },
    )

    assert upload_response.status_code == 202
    source = upload_response.json()

    delete_response = client.delete(
        f'/api/v1/notebooks/{notebook_id}/sources/{source["id"]}',
        headers=headers,
    )

    assert delete_response.status_code == 204

    assert calls["ownership"]["user_id"]
    assert str(calls["ownership"]["notebook_id"]) == notebook_id
    assert str(calls["ownership"]["source_id"]) == source["id"]
    assert calls["closed"] is True

def test_upload_schedules_ingestion_with_correct_ids(
    client, tmp_path, monkeypatch
):
    from app.api.routes import sources as sources_route
    from app.services import source_service

    scheduled = {}

    def fake_ingestion_task(**kwargs):
        scheduled.update(kwargs)

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)
    app = sources_route.router

    # Override the dependency used by the upload endpoint.
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[
        sources_route.get_ingestion_task
    ] = lambda: fake_ingestion_task

    token = register_and_login(
        client, "schedule_ingestion@example.com"
    )
    headers = {"Authorization": f"Bearer {token}"}
    notebook_id = create_notebook(client, headers)

    response = client.post(
        f"/api/v1/notebooks/{notebook_id}/sources",
        headers=headers,
        files={
            "file": (
                "scheduled.pdf",
                b"%PDF-1.4\nTest PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 202
    source = response.json()

    assert str(scheduled["source_id"]) == source["id"]
    assert scheduled["user_id"]



def test_cannot_delete_source_using_different_notebook_id(
    client, tmp_path, monkeypatch
):
    from app.services import source_service

    monkeypatch.setattr(source_service, "UPLOAD_DIR", tmp_path)

    token = register_and_login(client, "cross_notebook_owner@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    notebook_1_id = create_notebook(client, headers)
    notebook_2_id = create_notebook(client, headers)

    upload_response = client.post(
        f"/api/v1/notebooks/{notebook_1_id}/sources",
        headers=headers,
        files={
            "file": (
                "source_in_nb1.pdf",
                b"%PDF-1.4\nNotebook 1 content",
                "application/pdf",
            )
        },
    )

    assert upload_response.status_code == 202
    source = upload_response.json()
    pdf_path = tmp_path / f'{source["id"]}.pdf'
    assert pdf_path.exists()

    # Attempting to delete using notebook_2_id must fail with 404
    delete_response = client.delete(
        f'/api/v1/notebooks/{notebook_2_id}/sources/{source["id"]}',
        headers=headers,
    )

    assert delete_response.status_code == 404
    assert pdf_path.exists()

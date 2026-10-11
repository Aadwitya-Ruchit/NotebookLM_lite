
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

    assert upload_response.status_code == 201

    source = upload_response.json()
    assert source["filename"] == "test.pdf"
    assert source["file_size"] == len(pdf_content)
    assert source["file_type"] == "pdf"
    assert source["status"] == "PENDING"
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

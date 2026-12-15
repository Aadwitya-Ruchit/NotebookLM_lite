"""Automated tests for local and Cloudflare R2 PDF storage abstraction."""

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import settings
from app.rag.document_processor import ExtractedDocument, ExtractedPage
from app.services.ingestion_service import IngestionService
from app.services.storage import LocalStorageBackend, R2StorageBackend, get_storage_backend


class _FakeNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("Not Found")
        self.response = {
            "Error": {"Code": "404"},
            "ResponseMetadata": {"HTTPStatusCode": 404},
        }


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.put_calls: list[dict] = []

    def put_object(self, **kwargs) -> None:
        self.put_calls.append(kwargs)
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]

    def head_object(self, *, Bucket: str, Key: str) -> dict:
        if (Bucket, Key) not in self.objects:
            raise _FakeNotFoundError()
        return {"ContentLength": len(self.objects[(Bucket, Key)])}

    def download_fileobj(self, bucket: str, key: str, fileobj) -> None:
        if (bucket, key) not in self.objects:
            raise _FakeNotFoundError()
        fileobj.write(self.objects[(bucket, key)])

    def delete_object(self, *, Bucket: str, Key: str) -> None:
        self.objects.pop((Bucket, Key), None)


def test_local_storage_lifecycle(tmp_path):
    storage = LocalStorageBackend(lambda: tmp_path)
    stored = storage.save("user/nb/sample.pdf", b"%PDF-1.4\nhello")

    assert stored == str(tmp_path / "sample.pdf")
    assert storage.exists(stored) is True

    with storage.open_local_path(stored) as local_path:
        assert local_path == Path(stored)
        assert local_path.read_bytes().startswith(b"%PDF-1.4")

    token = storage.quarantine(stored)
    assert token is not None
    assert storage.exists(stored) is False

    storage.restore(stored, token)
    assert storage.exists(stored) is True

    token2 = storage.quarantine(stored)
    storage.finalize_delete(stored, token2)
    assert storage.exists(stored) is False
    assert not Path(token2).exists()


def test_r2_storage_private_upload_temp_download_and_safe_delete():
    fake_client = _FakeS3Client()
    storage = R2StorageBackend(
        endpoint_url="https://account.r2.cloudflarestorage.com",
        access_key_id="access-key",
        secret_access_key="secret-key",
        bucket_name="private-pdfs",
        client=fake_client,
    )

    key = "u1/n1/s1.pdf"
    stored_key = storage.save(key, b"%PDF-1.4\nr2-body")
    assert stored_key == key
    assert "ACL" not in fake_client.put_calls[0]
    assert fake_client.put_calls[0]["ContentType"] == "application/pdf"
    assert storage.exists(key) is True
    assert storage.exists("u1/n1/missing.pdf") is False

    seen_temp_path: Path | None = None
    with storage.open_local_path(key) as local_path:
        seen_temp_path = local_path
        assert local_path.is_file()
        assert local_path.read_bytes() == b"%PDF-1.4\nr2-body"

    assert seen_temp_path is not None
    assert not seen_temp_path.exists()

    # Rollback keeps the private object intact
    token = storage.quarantine(key)
    storage.restore(key, token)
    assert storage.exists(key) is True

    # Finalize removes it
    storage.finalize_delete(key, token)
    assert storage.exists(key) is False


def test_r2_storage_cleans_temp_file_on_error():
    fake_client = _FakeS3Client()
    storage = R2StorageBackend(
        endpoint_url="https://account.r2.cloudflarestorage.com",
        access_key_id="access-key",
        secret_access_key="secret-key",
        bucket_name="private-pdfs",
        client=fake_client,
    )
    key = storage.save("u1/n1/s2.pdf", b"%PDF-1.4\nerr")

    captured: list[Path] = []
    with pytest.raises(RuntimeError, match="boom"):
        with storage.open_local_path(key) as local_path:
            captured.append(local_path)
            raise RuntimeError("boom")

    assert len(captured) == 1
    assert not captured[0].exists()


def test_ingestion_service_works_through_r2_storage(monkeypatch):
    fake_client = _FakeS3Client()
    storage = R2StorageBackend(
        endpoint_url="https://account.r2.cloudflarestorage.com",
        access_key_id="access-key",
        secret_access_key="secret-key",
        bucket_name="private-pdfs",
        client=fake_client,
    )
    key = storage.save("u1/n1/doc.pdf", b"%PDF-1.4\ncontent")

    source = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        notebook_id=uuid4(),
        filename="doc.pdf",
        file_path=key,
        file_type="pdf",
        status="PENDING",
        error_message=None,
    )
    monkeypatch.setattr("app.services.ingestion_service.get_source_by_id", lambda **_: source)

    class _FakeDB:
        def commit(self):
            pass

        def rollback(self):
            pass

    class _FakeProcessor:
        def process(self, path: Path):
            assert path.is_file()
            return ExtractedDocument(pages=[ExtractedPage(page_number=1, text="R2 extracted text")], page_count=1)

    class _FakeEmbedder:
        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            return [[0.1, 0.2] for _ in texts]

    class _FakeVectorStore:
        def ensure_collection(self):
            pass

        def delete_source_chunks(self, **kwargs):
            pass

        def upsert_chunks(self, **kwargs):
            pass

    svc = IngestionService(
        document_processor=_FakeProcessor(),
        embedding_service=_FakeEmbedder(),
        vector_store=_FakeVectorStore(),
        storage=storage,
    )
    chunks = svc.prepare_chunks_from_source(db=_FakeDB(), source_id=source.id, user_id=source.user_id)
    assert len(chunks) == 1
    assert source.status == "COMPLETED"


def test_get_storage_backend_selection(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    assert isinstance(get_storage_backend(), LocalStorageBackend)

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "invalid")
    with pytest.raises(ValueError, match="Unsupported STORAGE_BACKEND"):
        get_storage_backend()

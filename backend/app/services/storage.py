"""Storage abstraction for uploaded PDFs (local filesystem and S3-compatible Cloudflare R2)."""

from contextlib import contextmanager
import logging
from pathlib import Path
import tempfile
from typing import Callable, Iterator, Protocol

from app.core.config import settings

logger = logging.getLogger(__name__)


class StorageBackend(Protocol):
    """Interface for storing, reading, and safely deleting private PDF objects."""

    def save(self, object_key: str, data: bytes) -> str:
        """Persist PDF bytes and return the stored path or object key."""

    def exists(self, stored_path: str) -> bool:
        """Return True if the stored PDF exists."""

    @contextmanager
    def open_local_path(self, stored_path: str) -> Iterator[Path]:
        """Yield a readable local Path for PDF extraction, cleaning up any temp file."""

    def quarantine(self, stored_path: str) -> str | None:
        """Prepare an object for rollback-safe deletion and return a restore token."""

    def restore(self, stored_path: str, token: str | None) -> None:
        """Restore a quarantined object if a database or vector delete fails."""

    def finalize_delete(self, stored_path: str, token: str | None) -> None:
        """Permanently remove the object after database and vector deletion commit."""


class LocalStorageBackend:
    """Local filesystem storage for development and single-node Compose."""

    def __init__(self, base_dir_getter: Callable[[], Path] | None = None) -> None:
        self._base_dir_getter = base_dir_getter or (lambda: Path(settings.UPLOAD_DIR))

    def save(self, object_key: str, data: bytes) -> str:
        base_dir = self._base_dir_getter()
        base_dir.mkdir(parents=True, exist_ok=True)
        file_path = base_dir / Path(object_key).name
        with file_path.open("wb") as saved_file:
            saved_file.write(data)
        return str(file_path)

    def exists(self, stored_path: str) -> bool:
        return bool(stored_path) and Path(stored_path).is_file()

    @contextmanager
    def open_local_path(self, stored_path: str) -> Iterator[Path]:
        yield Path(stored_path)

    def quarantine(self, stored_path: str) -> str | None:
        file_path = Path(stored_path)
        if not file_path.exists():
            return None
        quarantine_path = file_path.with_name(f".{file_path.name}.deleting")
        file_path.replace(quarantine_path)
        return str(quarantine_path)

    def restore(self, stored_path: str, token: str | None) -> None:
        if not token:
            return
        file_path = Path(stored_path)
        quarantine_path = Path(token)
        if quarantine_path.exists() and not file_path.exists():
            try:
                quarantine_path.replace(file_path)
            except OSError:
                logger.warning("Failed to restore quarantined local file %s", file_path)

    def finalize_delete(self, stored_path: str, token: str | None) -> None:
        target = Path(token) if token else Path(stored_path)
        try:
            target.unlink(missing_ok=True)
        except OSError:
            logger.warning("Failed to remove local file %s", target)


class R2StorageBackend:
    """Private S3-compatible object storage adapter for Cloudflare R2."""

    def __init__(
        self,
        *,
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        bucket_name: str | None = None,
        region_name: str | None = None,
        client=None,
    ) -> None:
        self.endpoint_url = (endpoint_url if endpoint_url is not None else settings.R2_ENDPOINT_URL).strip()
        self.access_key_id = (access_key_id if access_key_id is not None else settings.R2_ACCESS_KEY_ID).strip()
        self.secret_access_key = (
            secret_access_key if secret_access_key is not None else settings.R2_SECRET_ACCESS_KEY
        ).strip()
        self.bucket_name = (bucket_name if bucket_name is not None else settings.R2_BUCKET_NAME).strip()
        self.region_name = (region_name if region_name is not None else settings.R2_REGION).strip() or "auto"

        if client is not None:
            self._client = client
        else:
            if not all([self.endpoint_url, self.access_key_id, self.secret_access_key, self.bucket_name]):
                raise ValueError(
                    "R2 storage requires R2_ENDPOINT_URL, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, and R2_BUCKET_NAME."
                )
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name=self.region_name,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                ),
            )

    def save(self, object_key: str, data: bytes) -> str:
        self._client.put_object(
            Bucket=self.bucket_name,
            Key=object_key,
            Body=data,
            ContentType="application/pdf",
        )
        return object_key

    def exists(self, stored_path: str) -> bool:
        if not stored_path:
            return False
        try:
            self._client.head_object(Bucket=self.bucket_name, Key=stored_path)
            return True
        except Exception as exc:
            response = getattr(exc, "response", None)
            if isinstance(response, dict):
                code = str(response.get("Error", {}).get("Code", ""))
                status_code = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
                if code in {"404", "NoSuchKey", "NotFound"} or status_code == 404:
                    return False
            raise

    @contextmanager
    def open_local_path(self, stored_path: str) -> Iterator[Path]:
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_file:
                tmp_path = Path(tmp_file.name)
                self._client.download_fileobj(self.bucket_name, stored_path, tmp_file)
            yield tmp_path
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    def quarantine(self, stored_path: str) -> str | None:
        # Keep the private R2 object intact until Qdrant and PostgreSQL deletions commit.
        return stored_path or None

    def restore(self, stored_path: str, token: str | None) -> None:
        # No-op because R2 objects are only deleted in finalize_delete after commit.
        return None

    def finalize_delete(self, stored_path: str, token: str | None) -> None:
        key = token or stored_path
        if not key:
            return
        self._client.delete_object(Bucket=self.bucket_name, Key=key)


def get_storage_backend(base_dir_getter: Callable[[], Path] | None = None) -> StorageBackend:
    """Return the configured PDF storage backend."""
    backend = settings.STORAGE_BACKEND.strip().lower()
    if backend == "local":
        return LocalStorageBackend(base_dir_getter=base_dir_getter)
    if backend in {"r2", "s3"}:
        return R2StorageBackend()
    raise ValueError(f"Unsupported STORAGE_BACKEND: {settings.STORAGE_BACKEND!r}")

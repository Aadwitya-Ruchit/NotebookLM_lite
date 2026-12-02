"""PDF text extraction and cleaning for the RAG pipeline."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import settings


@dataclass(frozen=True)
class ExtractedPage:
    """Text extracted from one PDF page."""

    page_number: int
    text: str


@dataclass(frozen=True)
class ExtractedDocument:
    """Text extracted from a complete PDF."""

    pages: list[ExtractedPage]
    page_count: int


class DocumentProcessingError(Exception):
    """Base exception for PDF processing failures."""


class InvalidPDFError(DocumentProcessingError):
    """The PDF is corrupt, unreadable, or structurally invalid."""


class EmptyPDFError(DocumentProcessingError):
    """The PDF contains no pages."""


class EncryptedPDFError(DocumentProcessingError):
    """The PDF is password-protected and cannot be opened."""


class NoExtractableTextError(DocumentProcessingError):
    """The PDF contains no extractable text on any page."""


class PDFLimitError(DocumentProcessingError):
    """The PDF exceeds configured page, text size, or processing time limits."""


def clean_text(text: str) -> str:
    """Normalize extracted text without removing meaningful punctuation."""
    text = text.replace("\x00", "")

    # Preserve newlines and tabs; remove other Unicode control characters.
    text = "".join(
        char
        for char in text
        if char in "\n\t" or unicodedata.category(char) != "Cc"
    )

    # Normalize horizontal whitespace while preserving paragraph breaks.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


class DocumentProcessor:
    """Extract page-level text from a PDF file within configured resource bounds."""

    def __init__(
        self,
        max_pages: int | None = None,
        max_extracted_chars: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.max_pages = max_pages
        self.max_extracted_chars = max_extracted_chars
        self.timeout_seconds = timeout_seconds

    def _extract_document(
        self,
        pdf_path: Path,
        max_pages: int,
        max_extracted_chars: int,
        deadline: float | None,
    ) -> ExtractedDocument:
        """Extract and clean PDF pages, enforcing page, text, and time limits."""
        try:
            reader = PdfReader(str(pdf_path), strict=True)

            if reader.is_encrypted:
                try:
                    unlocked = reader.decrypt("")
                except Exception as exc:
                    raise EncryptedPDFError(
                        "The PDF is password-protected."
                    ) from exc

                if not unlocked:
                    raise EncryptedPDFError(
                        "The PDF is password-protected."
                    )

            page_count = len(reader.pages)

            if page_count == 0:
                raise EmptyPDFError("The PDF contains no pages.")

            if max_pages > 0 and page_count > max_pages:
                raise PDFLimitError(
                    f"The PDF exceeds the maximum allowed page count ({max_pages})."
                )

            pages: list[ExtractedPage] = []
            total_chars = 0

            for page_number, page in enumerate(reader.pages, start=1):
                if deadline is not None and time.monotonic() > deadline:
                    raise PDFLimitError("PDF processing timed out.")
                extracted = page.extract_text() or ""
                cleaned = clean_text(extracted)
                total_chars += len(cleaned)
                if max_extracted_chars > 0 and total_chars > max_extracted_chars:
                    raise PDFLimitError(
                        "The PDF extracted text exceeds the maximum allowed size."
                    )
                pages.append(
                    ExtractedPage(
                        page_number=page_number,
                        text=cleaned,
                    )
                )

        except DocumentProcessingError:
            raise
        except (PdfReadError, OSError, ValueError, KeyError) as exc:
            raise InvalidPDFError(
                "The PDF is invalid or could not be read."
            ) from exc
        except Exception as exc:
            # Keep library-specific errors behind a stable public exception.
            raise InvalidPDFError(
                "The PDF could not be processed."
            ) from exc

        if not any(page.text for page in pages):
            raise NoExtractableTextError(
                "The PDF contains no extractable text."
            )

        return ExtractedDocument(
            pages=pages,
            page_count=page_count,
        )

    def process(self, pdf_path: Path) -> ExtractedDocument:
        """Extract text from a PDF, preserving 1-based page numbers."""
        pdf_path = Path(pdf_path)
        max_pages = (
            self.max_pages if self.max_pages is not None else settings.MAX_PDF_PAGES
        )
        max_chars = (
            self.max_extracted_chars
            if self.max_extracted_chars is not None
            else settings.MAX_EXTRACTED_TEXT_CHARS
        )
        timeout_seconds = (
            self.timeout_seconds
            if self.timeout_seconds is not None
            else settings.PDF_PROCESSING_TIMEOUT_SECONDS
        )
        deadline = (
            time.monotonic() + timeout_seconds
            if timeout_seconds and timeout_seconds > 0
            else None
        )

        if timeout_seconds and timeout_seconds > 0:
            executor = ThreadPoolExecutor(max_workers=1)
            future = executor.submit(
                self._extract_document,
                pdf_path,
                max_pages,
                max_chars,
                deadline,
            )
            try:
                result = future.result(timeout=timeout_seconds)
            except FuturesTimeoutError as exc:
                future.cancel()
                executor.shutdown(wait=False, cancel_futures=True)
                raise PDFLimitError("PDF processing timed out.") from exc
            executor.shutdown(wait=True)
            return result

        return self._extract_document(pdf_path, max_pages, max_chars, deadline)
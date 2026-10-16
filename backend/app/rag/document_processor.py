"""PDF text extraction and cleaning for the RAG pipeline."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError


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
    """Extract page-level text from a PDF file."""

    def process(self, pdf_path: Path) -> ExtractedDocument:
        """Extract text from a PDF, preserving 1-based page numbers."""
        pdf_path = Path(pdf_path)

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

            pages: list[ExtractedPage] = []

            for page_number, page in enumerate(reader.pages, start=1):
                extracted = page.extract_text() or ""
                pages.append(
                    ExtractedPage(
                        page_number=page_number,
                        text=clean_text(extracted),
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
from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.rag.document_processor import (
    DocumentProcessor,
    EmptyPDFError,
    EncryptedPDFError,
    InvalidPDFError,
    NoExtractableTextError,
    clean_text,
)


@pytest.fixture
def processor() -> DocumentProcessor:
    return DocumentProcessor()


def create_pdf(
    path: Path,
    page_texts: list[str],
    *,
    password: str | None = None,
) -> None:
    """Create a valid PDF fixture with text on each requested page."""
    from io import BytesIO

    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader, PdfWriter

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)

    for text in page_texts:
        if text:
            pdf.drawString(40, 750, text)
        pdf.showPage()

    pdf.save()
    buffer.seek(0)

    reader = PdfReader(buffer)
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)

    if password:
        writer.encrypt(password)

    with path.open("wb") as pdf_file:
        writer.write(pdf_file)

def test_extracts_multiple_pages_with_one_based_numbers(
    tmp_path: Path,
    processor: DocumentProcessor,
) -> None:
    pdf_path = tmp_path / "multiple.pdf"
    create_pdf(pdf_path, ["First page", "Second page"])

    document = processor.process(pdf_path)

    assert document.page_count == 2
    assert [page.page_number for page in document.pages] == [1, 2]
    assert "First page" in document.pages[0].text
    assert "Second page" in document.pages[1].text


def test_clean_text_removes_controls_and_normalizes_whitespace() -> None:
    result = clean_text("Hello\x00   world\n\n\n  Next\tline\x01")

    assert "\x00" not in result
    assert "\x01" not in result
    assert "Hello world" in result
    assert "\n\n\n" not in result
    assert "Next line" in result


def test_rejects_pdf_with_no_pages(
    tmp_path: Path,
    processor: DocumentProcessor,
) -> None:
    pdf_path = tmp_path / "empty.pdf"
    writer = PdfWriter()

    with pdf_path.open("wb") as pdf_file:
        writer.write(pdf_file)

    with pytest.raises(EmptyPDFError):
        processor.process(pdf_path)


def test_rejects_corrupt_pdf(
    tmp_path: Path,
    processor: DocumentProcessor,
) -> None:
    pdf_path = tmp_path / "corrupt.pdf"
    pdf_path.write_bytes(b"This is not a PDF")

    with pytest.raises(InvalidPDFError):
        processor.process(pdf_path)


def test_rejects_password_protected_pdf(
    tmp_path: Path,
    processor: DocumentProcessor,
) -> None:
    pdf_path = tmp_path / "encrypted.pdf"
    create_pdf(pdf_path, ["Secret text"], password="test-password")

    with pytest.raises(EncryptedPDFError):
        processor.process(pdf_path)


def test_rejects_document_with_no_extractable_text(
    tmp_path: Path,
    processor: DocumentProcessor,
) -> None:
    pdf_path = tmp_path / "image_only.pdf"
    create_pdf(pdf_path, [""])

    with pytest.raises(NoExtractableTextError):
        processor.process(pdf_path)


def test_preserves_blank_page_when_another_page_has_text(
    tmp_path: Path,
    processor: DocumentProcessor,
) -> None:
    pdf_path = tmp_path / "mixed.pdf"
    create_pdf(pdf_path, ["Readable text", ""])

    document = processor.process(pdf_path)

    assert document.page_count == 2
    assert document.pages[0].text
    assert document.pages[1].page_number == 2
    assert document.pages[1].text == ""
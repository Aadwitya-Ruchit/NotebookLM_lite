
"""Split extracted PDF pages into overlapping, metadata-rich chunks."""

import re
from uuid import UUID

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.document_processor import ExtractedDocument

# Matches ALL-CAPS section headers (e.g. "ACADEMIC PROJECTS") or Markdown headings.
_SECTION_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+\S.*|[A-Z][A-Z0-9\s/&,\-]{2,50})$"
)
_BULLET_LINE_RE = re.compile(r"^(?:[\uf0b7•\-*]|\d+[.)])\s+")
_PROJECT_HEADER_RE = re.compile(r"^.+\|\s*.+\(\d{4}\)\s*$")


class DocumentChunker:
    """Create retrieval-ready chunks while preserving page and section boundaries."""

    def __init__(
        self,
        chunk_size: int = 800,
        chunk_overlap: int = 150,
    ) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than zero.")

        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError(
                "chunk_overlap must be non-negative and smaller than chunk_size."
            )

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", " ", ""],
            length_function=len,
            keep_separator=True,
        )

    @staticmethod
    def _is_section_heading(line: str) -> bool:
        stripped = line.strip()
        if not stripped or not any(ch.isalpha() for ch in stripped):
            return False
        if _BULLET_LINE_RE.match(stripped):
            return False
        return bool(_SECTION_HEADING_RE.fullmatch(stripped))

    @classmethod
    def _split_into_sections(cls, text: str) -> list[tuple[str | None, list[str]]]:
        """Group page lines under detected section headings."""
        sections: list[tuple[str | None, list[str]]] = []
        current_heading: str | None = None
        current_lines: list[str] = []

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if cls._is_section_heading(stripped):
                if current_heading is not None or current_lines:
                    sections.append((current_heading, current_lines))
                current_heading = stripped
                current_lines = []
            else:
                current_lines.append(stripped)

        if current_heading is not None or current_lines:
            sections.append((current_heading, current_lines))

        return sections

    @staticmethod
    def _group_atomic_entries(lines: list[str]) -> list[str]:
        """Group project headers/bullets and their continuation lines (e.g. CGPA/Percentage)."""
        entries: list[list[str]] = []
        in_project = False

        for line in lines:
            is_project_header = bool(_PROJECT_HEADER_RE.match(line))
            is_bullet = bool(_BULLET_LINE_RE.match(line))

            if is_project_header:
                entries.append([line])
                in_project = True
            elif is_bullet and not in_project:
                entries.append([line])
            elif entries:
                entries[-1].append(line)
            else:
                entries.append([line])

        return ["\n".join(group) for group in entries]

    def _split_page(self, page_text: str) -> list[str]:
        """Split a page into section-aware chunks, falling back to prose splitting."""
        sections = self._split_into_sections(page_text)
        heading_count = sum(1 for heading, _ in sections if heading is not None)

        if heading_count < 2:
            return self.splitter.split_text(page_text)

        page_chunks: list[str] = []
        for heading, body_lines in sections:
            full_text = "\n".join([heading, *body_lines]) if heading else "\n".join(body_lines)
            if not full_text.strip():
                continue

            if len(full_text) <= self.chunk_size:
                page_chunks.append(full_text)
                continue

            entries = self._group_atomic_entries(body_lines)
            prefix = f"{heading}\n" if heading else ""
            current = prefix

            for entry in entries:
                candidate = f"{current}{entry}" if current == prefix else f"{current}\n{entry}"
                if len(candidate) <= self.chunk_size:
                    current = candidate
                    continue

                if current != prefix and current.strip():
                    page_chunks.append(current.strip())
                    current = prefix

                if len(prefix) + len(entry) <= self.chunk_size:
                    current = f"{prefix}{entry}"
                else:
                    # Single entry exceeds chunk_size; keep section/project identity on every piece.
                    entry_lines = entry.splitlines()
                    has_project_header = len(entry_lines) > 1 and bool(
                        _PROJECT_HEADER_RE.match(entry_lines[0])
                    )
                    cont_prefix = f"{prefix}{entry_lines[0]}\n" if has_project_header else prefix
                    body_to_split = "\n".join(entry_lines[1:]) if has_project_header else entry
                    budget = self.chunk_size - len(cont_prefix)
                    if cont_prefix and budget > 0:
                        piece_splitter = RecursiveCharacterTextSplitter(
                            chunk_size=budget,
                            chunk_overlap=min(self.chunk_overlap, max(0, budget - 1)),
                            separators=["\n\n", "\n", " ", ""],
                            length_function=len,
                            keep_separator=True,
                        )
                        for piece in piece_splitter.split_text(body_to_split):
                            if piece.strip():
                                page_chunks.append(f"{cont_prefix}{piece}".strip())
                    else:
                        for idx, piece in enumerate(self.splitter.split_text(entry)):
                            if idx == 0 and prefix and len(prefix) + len(piece) <= self.chunk_size:
                                page_chunks.append(f"{prefix}{piece}".strip())
                            else:
                                page_chunks.append(piece.strip())

            if current != prefix and current.strip():
                page_chunks.append(current.strip())
            elif heading and not body_lines:
                page_chunks.append(heading)

        return page_chunks

    def chunk_document(
        self,
        document: ExtractedDocument,
        *,
        user_id: UUID,
        notebook_id: UUID,
        source_id: UUID,
        filename: str | None = None,
    ) -> list[Document]:
        """Chunk each non-empty page and attach trusted ownership metadata."""
        chunks: list[Document] = []

        for page in document.pages:
            if not page.text.strip():
                continue

            page_chunks = self._split_page(page.text)

            for chunk_text in page_chunks:
                if not chunk_text.strip():
                    continue

                metadata = {
                    "user_id": str(user_id),
                    "notebook_id": str(notebook_id),
                    "source_id": str(source_id),
                    "source_type": "pdf",
                    "page": page.page_number,
                    "chunk_index": len(chunks),
                }
                if filename is not None:
                    metadata["filename"] = filename

                chunks.append(
                    Document(
                        page_content=chunk_text,
                        metadata=metadata,
                    )
                )

        return chunks

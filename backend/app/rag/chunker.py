
"""Split extracted PDF pages into overlapping, metadata-rich chunks."""

from uuid import UUID

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.document_processor import ExtractedDocument


class DocumentChunker:
    """Create retrieval-ready chunks while preserving page boundaries."""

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

        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", " ", ""],
            length_function=len,
            keep_separator=True,
        )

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

            page_chunks = self.splitter.split_text(page.text)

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

"""Local text embedding generation."""

import numpy as np
from functools import lru_cache

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover
    SentenceTransformer = None  # type: ignore


class EmbeddingService:
    """Generate normalized embeddings using a local model."""

    MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
    VECTOR_SIZE = 384

    def __init__(self) -> None:
        if SentenceTransformer is None:
            raise RuntimeError("SentenceTransformer library is not installed; embedding functionality is unavailable.")
        self.model = SentenceTransformer(self.MODEL_NAME)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Convert texts into normalized embedding vectors."""
        if not texts:
            return []

        if any(not text.strip() for text in texts):
            raise ValueError("Texts must not be empty or whitespace-only.")

        vectors = self.model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

        if not np.isfinite(vectors).all():
            raise ValueError("Embedding generation produced non-finite values.")

        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        """Generate an embedding for a single search query."""
        return self.embed_texts([text])[0]


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Return a process-wide cached EmbeddingService so the model loads once."""
    return EmbeddingService()
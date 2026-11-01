"""Build token-budgeted context from retrieved notebook chunks."""


class ContextBuilder:
    """Format retrieved chunks into context for an LLM."""

    def __init__(self, max_tokens: int = 2500) -> None:
        if max_tokens <= 0:
            raise ValueError("max_tokens must be greater than zero.")

        self.max_tokens = max_tokens

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        """Approximate token count; actual counts depend on the LLM tokenizer."""
        return max(1, (len(text) + 3) // 4)

    def build_context(self, chunks: list[dict]) -> str:
        """Format PDF sources and notes within the estimated token budget."""
        context_parts: list[str] = []
        used_tokens = 0

        for chunk in chunks:
            text = chunk.get("text")
            metadata = chunk.get("metadata") or {}

            if not isinstance(text, str) or not text.strip():
                continue

            content_type = metadata.get("content_type", "source")

            if content_type == "note":
                title = metadata.get("title", "Untitled note")
                note_id = metadata.get("note_id", "Unknown")
                header = f"[Note: {title} | Note ID: {note_id}]"
            else:
                page = metadata.get("page", "Unknown")
                source_id = metadata.get("source_id", "Unknown")
                filename = metadata.get("filename")

                if filename:
                    header = f"[Source: {filename} | Page: {page}]"
                else:
                    header = f"[Source ID: {source_id} | Page: {page}]"

            section = f"{header}\n{text.strip()}"
            section_tokens = self._estimate_tokens(section)

            if used_tokens + section_tokens > self.max_tokens:
                remaining_tokens = self.max_tokens - used_tokens

                if remaining_tokens <= self._estimate_tokens(header):
                    break

                max_chars = (
                    remaining_tokens - self._estimate_tokens(header)
                ) * 4

                shortened_text = text.strip()[:max_chars].rstrip()

                if shortened_text:
                    context_parts.append(f"{header}\n{shortened_text}")

                break

            context_parts.append(section)
            used_tokens += section_tokens

        return "\n\n---\n\n".join(context_parts)
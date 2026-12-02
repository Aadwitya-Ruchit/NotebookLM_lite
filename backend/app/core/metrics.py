import math
import statistics
import threading
from collections import deque
from typing import Any


class MetricsCollector:
    """Thread-safe, bounded in-memory collector for operational RAG pipeline metrics."""

    def __init__(self, reservoir_size: int = 1000) -> None:
        self._reservoir_size = reservoir_size
        self._lock = threading.Lock()

        # Bounded reservoirs for latency measurements (in ms) and search sample metrics
        self._chat_latencies: deque[float] = deque(maxlen=reservoir_size)
        self._embedding_latencies: deque[float] = deque(maxlen=reservoir_size)
        self._vector_search_latencies: deque[float] = deque(maxlen=reservoir_size)
        self._retrieved_chunks_samples: deque[int] = deque(maxlen=reservoir_size)
        self._context_builder_latencies: deque[float] = deque(maxlen=reservoir_size)
        self._llm_generation_latencies: deque[float] = deque(maxlen=reservoir_size)
        self._citation_validation_latencies: deque[float] = deque(maxlen=reservoir_size)

        # Operational counters
        self._total_chat_requests: int = 0
        self._successful_chat_requests: int = 0
        self._failed_chat_requests: int = 0
        self._empty_retrieval_count: int = 0
        self._empty_context_count: int = 0

        self._total_llm_requests: int = 0
        self._successful_llm_requests: int = 0
        self._failed_llm_requests: int = 0
        self._llm_error_categories: dict[str, int] = {}

        self._total_retrieved_chunks: int = 0
        self._total_context_tokens_estimated: int = 0
        self._context_constructions_count: int = 0

        self._llm_prompt_tokens: int = 0
        self._llm_completion_tokens: int = 0
        self._llm_total_tokens: int = 0
        self._llm_token_usage_unavailable_count: int = 0

        self._citation_validation_total: int = 0
        self._citation_validation_failed: int = 0
        self._citation_validation_failure_reasons: dict[str, int] = {}

    def record_chat(
        self,
        duration_ms: float,
        *,
        success: bool = True,
        empty_retrieval: bool = False,
        empty_context: bool = False,
    ) -> None:
        with self._lock:
            self._total_chat_requests += 1
            if success:
                self._successful_chat_requests += 1
            else:
                self._failed_chat_requests += 1

            if empty_retrieval:
                self._empty_retrieval_count += 1
            if empty_context:
                self._empty_context_count += 1

            if duration_ms is not None and isinstance(duration_ms, (int, float)) and math.isfinite(duration_ms) and duration_ms >= 0:
                self._chat_latencies.append(float(duration_ms))

    def record_embedding(self, duration_ms: float, *, success: bool = True) -> None:
        with self._lock:
            if duration_ms is not None and isinstance(duration_ms, (int, float)) and math.isfinite(duration_ms) and duration_ms >= 0:
                self._embedding_latencies.append(float(duration_ms))

    def record_vector_search(
        self,
        duration_ms: float,
        chunk_count: int = 0,
        *,
        success: bool = True,
    ) -> None:
        with self._lock:
            valid_duration = (
                duration_ms is not None
                and isinstance(duration_ms, (int, float))
                and math.isfinite(duration_ms)
                and duration_ms >= 0
            )
            if valid_duration:
                self._vector_search_latencies.append(float(duration_ms))
                self._retrieved_chunks_samples.append(chunk_count if success and chunk_count > 0 else 0)
            if success and chunk_count > 0:
                self._total_retrieved_chunks += chunk_count

    def record_context_construction(
        self,
        duration_ms: float,
        token_estimate: int = 0,
        *,
        success: bool = True,
    ) -> None:
        with self._lock:
            if duration_ms is not None and isinstance(duration_ms, (int, float)) and math.isfinite(duration_ms) and duration_ms >= 0:
                self._context_builder_latencies.append(float(duration_ms))
            if success:
                self._context_constructions_count += 1
                if token_estimate > 0:
                    self._total_context_tokens_estimated += token_estimate

    def record_llm_generation(
        self,
        duration_ms: float,
        *,
        success: bool = True,
        usage: dict[str, Any] | None = None,
        error_type: str | None = None,
    ) -> None:
        with self._lock:
            self._total_llm_requests += 1
            if success:
                self._successful_llm_requests += 1
            else:
                self._failed_llm_requests += 1
                category = error_type or "UnknownError"
                self._llm_error_categories[category] = (
                    self._llm_error_categories.get(category, 0) + 1
                )

            if duration_ms is not None and isinstance(duration_ms, (int, float)) and math.isfinite(duration_ms) and duration_ms >= 0:
                self._llm_generation_latencies.append(float(duration_ms))

            if usage:
                if usage.get("status") == "unavailable":
                    self._llm_token_usage_unavailable_count += 1
                else:
                    pt = usage.get("prompt_tokens")
                    ct = usage.get("completion_tokens")
                    tt = usage.get("total_tokens")
                    if isinstance(pt, int):
                        self._llm_prompt_tokens += pt
                    if isinstance(ct, int):
                        self._llm_completion_tokens += ct
                    if isinstance(tt, int):
                        self._llm_total_tokens += tt
                    elif isinstance(pt, int) and isinstance(ct, int):
                        self._llm_total_tokens += pt + ct
            else:
                self._llm_token_usage_unavailable_count += 1

    def record_citation_validation(
        self,
        duration_ms: float,
        *,
        is_valid: bool,
        failure_reasons: list[str] | None = None,
    ) -> None:
        with self._lock:
            self._citation_validation_total += 1
            if not is_valid:
                self._citation_validation_failed += 1
                for reason in failure_reasons or ["unknown"]:
                    self._citation_validation_failure_reasons[reason] = (
                        self._citation_validation_failure_reasons.get(reason, 0) + 1
                    )
            if duration_ms is not None and isinstance(duration_ms, (int, float)) and math.isfinite(duration_ms) and duration_ms >= 0:
                self._citation_validation_latencies.append(float(duration_ms))

    @staticmethod
    def _calc_stats(samples: list[float]) -> dict[str, Any]:
        """Compute count, average, P50, P95, min, and max latency."""
        if not samples:
            return {
                "count": 0,
                "avg_ms": None,
                "p50_ms": None,
                "p95_ms": None,
                "min_ms": None,
                "max_ms": None,
            }

        sorted_samples = sorted(samples)
        n = len(sorted_samples)
        avg_ms = round(sum(sorted_samples) / n, 2)
        p50_ms = round(statistics.median(sorted_samples), 2)
        p95_idx = min(n - 1, math.ceil(0.95 * n) - 1)
        p95_ms = round(sorted_samples[p95_idx], 2)
        min_ms = round(sorted_samples[0], 2)
        max_ms = round(sorted_samples[-1], 2)

        return {
            "count": n,
            "avg_ms": avg_ms,
            "p50_ms": p50_ms,
            "p95_ms": p95_ms,
            "min_ms": min_ms,
            "max_ms": max_ms,
        }

    def get_summary(self) -> dict[str, Any]:
        """Return a structured summary of operational metrics."""
        with self._lock:
            chat_stats = self._calc_stats(list(self._chat_latencies))
            embedding_stats = self._calc_stats(list(self._embedding_latencies))
            vector_stats = self._calc_stats(list(self._vector_search_latencies))
            context_stats = self._calc_stats(list(self._context_builder_latencies))
            llm_stats = self._calc_stats(list(self._llm_generation_latencies))
            citation_stats = self._calc_stats(list(self._citation_validation_latencies))

            total_chats = self._total_chat_requests
            empty_retrieval_rate = (
                round(self._empty_retrieval_count / total_chats, 4)
                if total_chats > 0
                else 0.0
            )
            empty_context_rate = (
                round(self._empty_context_count / total_chats, 4)
                if total_chats > 0
                else 0.0
            )
            chat_failure_rate = (
                round(self._failed_chat_requests / total_chats, 4)
                if total_chats > 0
                else 0.0
            )

            total_llm = self._total_llm_requests
            llm_failure_rate = (
                round(self._failed_llm_requests / total_llm, 4)
                if total_llm > 0
                else 0.0
            )

            avg_chunks_per_search = (
                round(sum(self._retrieved_chunks_samples) / len(self._retrieved_chunks_samples), 2)
                if self._retrieved_chunks_samples
                else 0.0
            )
            avg_estimated_tokens_per_context = (
                round(self._total_context_tokens_estimated / self._context_constructions_count, 2)
                if self._context_constructions_count > 0
                else 0.0
            )

            return {
                "latency_ms": {
                    "chat_total": chat_stats,
                    "query_embedding": embedding_stats,
                    "vector_retrieval": vector_stats,
                    "context_building": context_stats,
                    "llm_generation": llm_stats,
                    "citation_validation": citation_stats,
                },
                "rag_quality": {
                    "total_chat_requests": total_chats,
                    "successful_chat_requests": self._successful_chat_requests,
                    "failed_chat_requests": self._failed_chat_requests,
                    "chat_failure_rate": chat_failure_rate,
                    "empty_retrieval_count": self._empty_retrieval_count,
                    "empty_retrieval_rate": empty_retrieval_rate,
                    "empty_context_count": self._empty_context_count,
                    "empty_context_rate": empty_context_rate,
                    "total_chunks_retrieved": self._total_retrieved_chunks,
                    "avg_chunks_per_search": avg_chunks_per_search,
                    "total_context_tokens_estimated": self._total_context_tokens_estimated,
                    "avg_estimated_tokens_per_context": avg_estimated_tokens_per_context,
                    "citation_validation": {
                        "status": "available",
                        "total_validated": self._citation_validation_total,
                        "passed_count": self._citation_validation_total - self._citation_validation_failed,
                        "failure_count": self._citation_validation_failed,
                        "failure_rate": (
                            round(self._citation_validation_failed / self._citation_validation_total, 4)
                            if self._citation_validation_total > 0
                            else 0.0
                        ),
                        "failure_reasons": dict(self._citation_validation_failure_reasons),
                    },
                },
                "llm_usage": {
                    "total_llm_requests": total_llm,
                    "successful_llm_requests": self._successful_llm_requests,
                    "failed_llm_requests": self._failed_llm_requests,
                    "llm_failure_rate": llm_failure_rate,
                    "error_categories": dict(self._llm_error_categories),
                    "prompt_tokens": self._llm_prompt_tokens,
                    "completion_tokens": self._llm_completion_tokens,
                    "total_tokens": self._llm_total_tokens,
                    "usage_unavailable_count": self._llm_token_usage_unavailable_count,
                },
            }

    def reset(self) -> None:
        """Clear all metrics and counters (for testing)."""
        with self._lock:
            self._chat_latencies.clear()
            self._embedding_latencies.clear()
            self._vector_search_latencies.clear()
            self._retrieved_chunks_samples.clear()
            self._context_builder_latencies.clear()
            self._llm_generation_latencies.clear()
            self._citation_validation_latencies.clear()

            self._total_chat_requests = 0
            self._successful_chat_requests = 0
            self._failed_chat_requests = 0
            self._empty_retrieval_count = 0
            self._empty_context_count = 0

            self._total_llm_requests = 0
            self._successful_llm_requests = 0
            self._failed_llm_requests = 0
            self._llm_error_categories.clear()

            self._total_retrieved_chunks = 0
            self._total_context_tokens_estimated = 0
            self._context_constructions_count = 0

            self._llm_prompt_tokens = 0
            self._llm_completion_tokens = 0
            self._llm_total_tokens = 0
            self._llm_token_usage_unavailable_count = 0

            self._citation_validation_total = 0
            self._citation_validation_failed = 0
            self._citation_validation_failure_reasons.clear()


# Global singleton instance
metrics_collector = MetricsCollector()

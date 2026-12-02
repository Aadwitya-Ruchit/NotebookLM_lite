"""Tests for Day 18 operational metrics collector and endpoint."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.metrics import MetricsCollector, metrics_collector


@pytest.fixture(autouse=True)
def reset_global_metrics():
    """Reset the global metrics collector before and after each test."""
    metrics_collector.reset()
    yield
    metrics_collector.reset()


def test_metrics_collector_empty_state():
    collector = MetricsCollector()
    summary = collector.get_summary()

    # Latencies start with 0 count and None aggregates
    for stage in [
        "chat_total",
        "query_embedding",
        "vector_retrieval",
        "context_building",
        "llm_generation",
    ]:
        assert summary["latency_ms"][stage]["count"] == 0
        assert summary["latency_ms"][stage]["avg_ms"] is None
        assert summary["latency_ms"][stage]["p50_ms"] is None
        assert summary["latency_ms"][stage]["p95_ms"] is None

    # Citation validation starts empty with status='available'
    assert summary["latency_ms"]["citation_validation"]["count"] == 0
    assert summary["latency_ms"]["citation_validation"]["avg_ms"] is None
    assert summary["latency_ms"]["citation_validation"]["p50_ms"] is None
    assert summary["rag_quality"]["citation_validation"]["status"] == "available"
    assert summary["rag_quality"]["citation_validation"]["total_validated"] == 0
    assert summary["rag_quality"]["citation_validation"]["failure_count"] == 0

    # Quality indicators start at 0
    assert summary["rag_quality"]["total_chat_requests"] == 0
    assert summary["rag_quality"]["chat_failure_rate"] == 0.0
    assert summary["rag_quality"]["empty_retrieval_rate"] == 0.0
    assert summary["rag_quality"]["empty_context_rate"] == 0.0


def test_metrics_collector_latency_percentiles():
    collector = MetricsCollector()

    # Record 100 latency samples from 1ms to 100ms
    for i in range(1, 101):
        collector.record_chat(float(i), success=True)

    summary = collector.get_summary()
    chat_lat = summary["latency_ms"]["chat_total"]

    assert chat_lat["count"] == 100
    assert chat_lat["min_ms"] == 1.0
    assert chat_lat["max_ms"] == 100.0
    assert chat_lat["avg_ms"] == 50.5
    assert chat_lat["p50_ms"] == 50.5
    assert chat_lat["p95_ms"] == 95.0


def test_metrics_collector_quality_rates():
    collector = MetricsCollector()

    # Record 10 chats: 6 normal success, 2 empty retrieval, 1 empty context, 1 failure
    for _ in range(6):
        collector.record_chat(50.0, success=True, empty_retrieval=False, empty_context=False)
    for _ in range(2):
        collector.record_chat(30.0, success=True, empty_retrieval=True, empty_context=False)
    collector.record_chat(40.0, success=True, empty_retrieval=False, empty_context=True)
    collector.record_chat(20.0, success=False)

    summary = collector.get_summary()
    quality = summary["rag_quality"]

    assert quality["total_chat_requests"] == 10
    assert quality["successful_chat_requests"] == 9
    assert quality["failed_chat_requests"] == 1
    assert quality["chat_failure_rate"] == 0.1
    assert quality["empty_retrieval_count"] == 2
    assert quality["empty_retrieval_rate"] == 0.2
    assert quality["empty_context_count"] == 1
    assert quality["empty_context_rate"] == 0.1


def test_metrics_collector_vector_and_context_metrics():
    collector = MetricsCollector()

    collector.record_vector_search(15.0, chunk_count=5, success=True)
    collector.record_vector_search(25.0, chunk_count=3, success=True)
    collector.record_vector_search(10.0, chunk_count=0, success=False)

    collector.record_context_construction(5.0, token_estimate=300, success=True)
    collector.record_context_construction(7.0, token_estimate=500, success=True)

    summary = collector.get_summary()
    quality = summary["rag_quality"]

    assert quality["total_chunks_retrieved"] == 8
    # 2 successful searches out of 3 total in latency reservoir
    assert quality["avg_chunks_per_search"] == 2.67  # 8 / 3 (total searches in reservoir)
    assert quality["total_context_tokens_estimated"] == 800
    assert quality["avg_estimated_tokens_per_context"] == 400.0


def test_metrics_collector_llm_usage_and_failure_rate():
    collector = MetricsCollector()

    # Success with token counts
    collector.record_llm_generation(
        200.0,
        success=True,
        usage={"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
    )
    # Success without token counts (unavailable)
    collector.record_llm_generation(
        180.0,
        success=True,
        usage={"status": "unavailable"},
    )
    # Failed LLM call
    collector.record_llm_generation(100.0, success=False)

    summary = collector.get_summary()
    llm = summary["llm_usage"]

    assert llm["total_llm_requests"] == 3
    assert llm["successful_llm_requests"] == 2
    assert llm["failed_llm_requests"] == 1
    assert llm["llm_failure_rate"] == 0.3333
    assert llm["prompt_tokens"] == 120
    assert llm["completion_tokens"] == 45
    assert llm["total_tokens"] == 165
    assert llm["usage_unavailable_count"] == 2


def test_metrics_collector_bounded_reservoir():
    collector = MetricsCollector(reservoir_size=50)

    # Insert 150 items
    for i in range(150):
        collector.record_embedding(float(i), success=True)

    summary = collector.get_summary()
    emb_lat = summary["latency_ms"]["query_embedding"]

    assert emb_lat["count"] == 50
    # Oldest items (0-99) were evicted, retaining 100-149
    assert emb_lat["min_ms"] == 100.0
    assert emb_lat["max_ms"] == 149.0


def test_metrics_collector_bounded_search_chunks_accuracy():
    """Verify avg_chunks_per_search uses bounded reservoir matching search latency."""
    collector = MetricsCollector(reservoir_size=50)

    # First record 100 searches each returning 2 chunks
    for _ in range(100):
        collector.record_vector_search(10.0, chunk_count=2, success=True)

    # Then record 50 searches each returning 6 chunks
    for _ in range(50):
        collector.record_vector_search(15.0, chunk_count=6, success=True)

    summary = collector.get_summary()
    quality = summary["rag_quality"]

    # Cumulative counter retains all 150 observations: 100*2 + 50*6 = 500
    assert quality["total_chunks_retrieved"] == 500
    # Bounded reservoir retains only the latest 50 observations (all with 6 chunks): avg must be 6.0
    assert quality["avg_chunks_per_search"] == 6.0


def test_metrics_collector_thread_safety():
    collector = MetricsCollector()

    def worker():
        for _ in range(100):
            collector.record_chat(10.0, success=True)
            collector.record_embedding(5.0, success=True)
            collector.record_vector_search(8.0, chunk_count=2, success=True)
            collector.record_context_construction(2.0, token_estimate=50, success=True)
            collector.record_llm_generation(
                50.0, success=True, usage={"prompt_tokens": 10, "completion_tokens": 5}
            )

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(worker) for _ in range(5)]
        for f in futures:
            f.result()

    summary = collector.get_summary()
    assert summary["rag_quality"]["total_chat_requests"] == 500
    assert summary["rag_quality"]["total_chunks_retrieved"] == 1000
    assert summary["llm_usage"]["total_llm_requests"] == 500
    assert summary["llm_usage"]["prompt_tokens"] == 5000
    assert summary["llm_usage"]["completion_tokens"] == 2500


def test_metrics_collector_rejects_nan_and_inf_latencies():
    """Verify that NaN, Infinity, negative values, and non-numeric latencies are rejected."""
    collector = MetricsCollector()

    for bad_val in [float("nan"), float("inf"), float("-inf"), -50.0, None, "50"]:
        collector.record_chat(bad_val, success=True)
        collector.record_embedding(bad_val, success=True)
        collector.record_vector_search(bad_val, chunk_count=1, success=True)
        collector.record_context_construction(bad_val, token_estimate=10, success=True)
        collector.record_llm_generation(bad_val, success=True)

    summary = collector.get_summary()
    assert summary["latency_ms"]["chat_total"]["count"] == 0
    assert summary["latency_ms"]["chat_total"]["avg_ms"] is None
    assert summary["latency_ms"]["query_embedding"]["count"] == 0
    assert summary["latency_ms"]["vector_retrieval"]["count"] == 0
    assert summary["latency_ms"]["context_building"]["count"] == 0
    assert summary["latency_ms"]["llm_generation"]["count"] == 0


def test_get_metrics_endpoint_unauthenticated(client):
    response = client.get("/api/v1/metrics")
    assert response.status_code == 401


def test_get_metrics_endpoint_ordinary_user_forbidden(client):
    """Ordinary authenticated users cannot access global operational metrics."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "metrics_user@example.com", "password": "password123"},
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "metrics_user@example.com", "password": "password123"},
    )
    token = login_resp.json()["access_token"]

    response = client.get(
        "/api/v1/metrics",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert "restricted to administrators" in response.json()["detail"]


def test_get_metrics_endpoint_authorized_admin(client):
    """Authorized administrator can access global operational metrics."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "admin@example.com", "password": "password123"},
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "password123"},
    )
    token = login_resp.json()["access_token"]

    # Record some sample metrics
    metrics_collector.record_chat(42.5, success=True)
    metrics_collector.record_embedding(12.0, success=True)

    response = client.get(
        "/api/v1/metrics",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    data = response.json()

    assert "latency_ms" in data
    assert "rag_quality" in data
    assert "llm_usage" in data
    assert data["latency_ms"]["chat_total"]["count"] == 1
    assert data["latency_ms"]["chat_total"]["avg_ms"] == 42.5
    assert data["latency_ms"]["chat_total"]["p50_ms"] == 42.5
    assert data["rag_quality"]["citation_validation"]["status"] == "available"
    assert data["rag_quality"]["total_chat_requests"] == 1


def test_metrics_collector_citation_validation_tracking():
    collector = MetricsCollector()
    collector.record_citation_validation(1.2, is_valid=True)
    collector.record_citation_validation(2.4, is_valid=False, failure_reasons=["page_mismatch", "unsupported_claim"])

    summary = collector.get_summary()
    cit_lat = summary["latency_ms"]["citation_validation"]
    cit_qual = summary["rag_quality"]["citation_validation"]

    assert cit_lat["count"] == 2
    assert cit_lat["avg_ms"] == 1.8
    assert cit_lat["p50_ms"] == 1.8
    assert cit_qual["status"] == "available"
    assert cit_qual["total_validated"] == 2
    assert cit_qual["passed_count"] == 1
    assert cit_qual["failure_count"] == 1
    assert cit_qual["failure_rate"] == 0.5
    assert cit_qual["failure_reasons"] == {"page_mismatch": 1, "unsupported_claim": 1}


def test_metrics_p50_odd_count_and_llm_error_categories():
    collector = MetricsCollector()
    for val in (10.0, 50.0, 20.0):
        collector.record_chat(val, success=True)

    collector.record_llm_generation(120.0, success=False, error_type="LLMTimeoutError")
    collector.record_llm_generation(80.0, success=False, error_type="LLMTimeoutError")
    collector.record_llm_generation(40.0, success=False, error_type="LLMRateLimitError")

    summary = collector.get_summary()
    assert summary["latency_ms"]["chat_total"]["p50_ms"] == 20.0
    assert summary["llm_usage"]["failed_llm_requests"] == 3
    assert summary["llm_usage"]["error_categories"] == {
        "LLMTimeoutError": 2,
        "LLMRateLimitError": 1,
    }


def test_benchmark_markdown_report_generation():
    from scripts.benchmark_rag import build_markdown_performance_report

    sample_report = {
        "generated_at": "2026-12-02T00:00:00+00:00",
        "configuration": {
            "requests": 5,
            "concurrencies": [1],
            "llm_mode": "mock_stub",
            "llm_provider": "stub",
            "llm_model": "stub-deterministic-v1",
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "vector_size": 384,
            "rate_limit_enabled": False,
        },
        "scenarios": [
            {
                "requests": 5,
                "concurrency": 1,
                "wall_duration_s": 0.5,
                "throughput_rps": 10.0,
                "error_count": 0,
                "error_rate": 0.0,
                "client_latency_ms": {
                    "count": 5,
                    "avg_ms": 100.0,
                    "p50_ms": 98.0,
                    "p95_ms": 115.0,
                    "min_ms": 90.0,
                    "max_ms": 115.0,
                },
                "server_metrics": MetricsCollector().get_summary(),
            }
        ],
        "limitations": ["Mock stub LLM used."],
    }

    md = build_markdown_performance_report(sample_report)
    assert "# RAG Pipeline Performance Benchmark Report" in md
    assert "mock_stub" in md
    assert "| 1 | 5 | 0.500 | 10.00 | 0 | 0.00% | 100.0 | 98.0 | 115.0 |" in md
    assert "Mock stub LLM used." in md

import json
import time
from uuid import uuid4

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app.core.config import settings
from app.core.correlation import CorrelationIdMiddleware
from app.core.rate_limit import (
    InMemoryRateLimiter,
    RateLimitMiddleware,
    extract_client_ip,
    extract_client_key,
    parse_rate_limit,
)
from app.core.security import create_access_token


def test_parse_rate_limit():
    assert parse_rate_limit("5/minute") == (5, 60)
    assert parse_rate_limit("10/second") == (10, 1)
    assert parse_rate_limit("100/hour") == (100, 3600)
    assert parse_rate_limit("1000/day") == (1000, 86400)
    assert parse_rate_limit("25/30s") == (25, 30)
    assert parse_rate_limit("invalid") == (60, 60)
    assert parse_rate_limit("") == (60, 60)


def test_client_ip_extraction_and_proxy_trust():
    trusted = ["127.0.0.1", "10.0.0.1"]

    # 1. Direct connection from untrusted IP ignores XFF
    scope_untrusted = {
        "type": "http",
        "client": ("198.51.100.25", 54321),
        "headers": [(b"x-forwarded-for", b"203.0.113.195, 10.0.0.1")],
    }
    assert extract_client_ip(scope_untrusted, trusted) == "198.51.100.25"

    # 2. Connection from trusted proxy honors valid XFF chain (first untrusted from right)
    scope_trusted = {
        "type": "http",
        "client": ("127.0.0.1", 54321),
        "headers": [(b"x-forwarded-for", b"203.0.113.195, 10.0.0.1")],
    }
    assert extract_client_ip(scope_trusted, trusted) == "203.0.113.195"

    # 3. Malformed IP in XFF falls back safely to direct connection
    scope_malformed = {
        "type": "http",
        "client": ("127.0.0.1", 54321),
        "headers": [(b"x-forwarded-for", b"not-a-valid-ip; drop table")],
    }
    assert extract_client_ip(scope_malformed, trusted) == "127.0.0.1"

    # 4. Hostile chain with invalid hop before trusted proxy falls back to direct connection
    scope_hostile = {
        "type": "http",
        "client": ("127.0.0.1", 54321),
        "headers": [(b"x-forwarded-for", b"198.51.100.99, invalid-hop, 10.0.0.1")],
    }
    assert extract_client_ip(scope_hostile, trusted) == "127.0.0.1"

    # 5. Attacker prepends fake IP to XFF: proxy appends true client IP
    scope_spoof_attempt = {
        "type": "http",
        "client": ("127.0.0.1", 54321),
        "headers": [(b"x-forwarded-for", b"1.1.1.1, 203.0.113.50, 10.0.0.1")],
    }
    # Stops at first untrusted hop from right (203.0.113.50), ignoring 1.1.1.1
    assert extract_client_ip(scope_spoof_attempt, trusted) == "203.0.113.50"

    # 6. IPv4 with port and IPv6 with brackets/port are normalized
    scope_with_ports = {
        "type": "http",
        "client": ("127.0.0.1", 54321),
        "headers": [(b"x-forwarded-for", b"198.51.100.20:44321, 10.0.0.1")],
    }
    assert extract_client_ip(scope_with_ports, trusted) == "198.51.100.20"


def test_client_ip_extraction_trusted_proxy_hops():
    # Dynamic direct IP (simulating Cloud Run GFE / managed proxy not in TRUSTED_PROXIES)
    dynamic_direct = ("169.254.1.1", 54321)

    # 1. TRUSTED_PROXY_HOPS=1: ignores spoofed leftmost IP and returns rightmost hop
    scope_spoofed = {
        "type": "http",
        "client": dynamic_direct,
        "headers": [(b"x-forwarded-for", b"1.2.3.4, 203.0.113.9")],
    }
    assert extract_client_ip(scope_spoofed, [], trusted_proxy_hops=1) == "203.0.113.9"

    # 2. TRUSTED_PROXY_HOPS=0 with untrusted direct IP ignores X-Forwarded-For completely
    assert extract_client_ip(scope_spoofed, ["127.0.0.1"], trusted_proxy_hops=0) == "169.254.1.1"

    # 3. Malformed hop in traversed X-Forwarded-For falls back safely to direct_ip
    scope_malformed_right = {
        "type": "http",
        "client": dynamic_direct,
        "headers": [(b"x-forwarded-for", b"203.0.113.9, not-an-ip")],
    }
    assert extract_client_ip(scope_malformed_right, [], trusted_proxy_hops=1) == "169.254.1.1"

    scope_malformed_second = {
        "type": "http",
        "client": dynamic_direct,
        "headers": [(b"x-forwarded-for", b"1.2.3.4, bad-hop, 10.0.0.1")],
    }
    assert extract_client_ip(scope_malformed_second, [], trusted_proxy_hops=2) == "169.254.1.1"

    # 4. Multi-hop (TRUSTED_PROXY_HOPS=2) picks hops[-2]
    scope_multihop = {
        "type": "http",
        "client": dynamic_direct,
        "headers": [(b"x-forwarded-for", b"1.2.3.4, 203.0.113.9, 10.0.0.1")],
    }
    assert extract_client_ip(scope_multihop, [], trusted_proxy_hops=2) == "203.0.113.9"

    # 5. Fewer than trusted_proxy_hops hops falls back safely to direct_ip
    scope_too_few = {
        "type": "http",
        "client": dynamic_direct,
        "headers": [(b"x-forwarded-for", b"203.0.113.9")],
    }
    assert extract_client_ip(scope_too_few, [], trusted_proxy_hops=2) == "169.254.1.1"


def test_in_memory_rate_limiter_deterministic_sliding_window():
    current_time = 1000.0
    limiter = InMemoryRateLimiter(time_func=lambda: current_time)

    key = "test_key"
    max_reqs = 3
    window = 10

    # 3 requests allowed
    for _ in range(max_reqs):
        allowed, retry_after = limiter.check_rate_limit(key, max_reqs, window)
        assert allowed is True
        assert retry_after == 0

    # 4th request within window rejected
    allowed, retry_after = limiter.check_rate_limit(key, max_reqs, window)
    assert allowed is False
    assert retry_after == 10

    # Advance time by 6 seconds (not enough for all 3 to expire, but first should expire after 10)
    current_time += 6.0
    allowed, retry_after = limiter.check_rate_limit(key, max_reqs, window)
    assert allowed is False
    assert retry_after == 4

    # Advance time past the 10-second mark from original requests
    current_time += 5.0  # now 1011.0
    allowed, retry_after = limiter.check_rate_limit(key, max_reqs, window)
    assert allowed is True
    assert retry_after == 0


def test_in_memory_rate_limiter_memory_bounding():
    current_time = 1000.0
    limiter = InMemoryRateLimiter(time_func=lambda: current_time, max_keys=20)

    # Insert 50 distinct keys
    for i in range(50):
        limiter.check_rate_limit(f"key_{i}", max_requests=5, window_seconds=60)

    # Storage should be bounded and not exceed max_keys
    with limiter._lock:
        assert len(limiter._storage) <= 20


def test_rate_limit_middleware_blocks_after_threshold(monkeypatch):
    current_time = 1000.0
    limiter = InMemoryRateLimiter(time_func=lambda: current_time)

    test_app = FastAPI()
    test_app.add_middleware(RateLimitMiddleware, limiter=limiter)
    test_app.add_middleware(CorrelationIdMiddleware)

    @test_app.post("/api/v1/auth/login")
    def login_endpoint():
        return {"status": "ok"}

    @test_app.get("/api/v1/health")
    def health_endpoint():
        return {"status": "ok"}

    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_LOGIN", "2/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    client = TestClient(test_app)

    # Request 1 & 2: Success
    res1 = client.post("/api/v1/auth/login")
    assert res1.status_code == 200

    res2 = client.post("/api/v1/auth/login")
    assert res2.status_code == 200

    # Request 3: Exceeds limit -> 429
    res3 = client.post("/api/v1/auth/login")
    assert res3.status_code == 429
    assert "Retry-After" in res3.headers
    assert int(res3.headers["Retry-After"]) > 0
    assert "X-Request-ID" in res3.headers

    body = res3.json()
    assert "Rate limit exceeded" in body["detail"]
    assert "request_id" in body

    # Health check is not rate limited
    res_health = client.get("/api/v1/health")
    assert res_health.status_code == 200

    # Advance time past window -> Request succeeds again
    current_time += 61.0
    res4 = client.post("/api/v1/auth/login")
    assert res4.status_code == 200


def test_authenticated_rate_limiting_isolated_by_user(monkeypatch):
    current_time = 1000.0
    limiter = InMemoryRateLimiter(time_func=lambda: current_time)

    test_app = FastAPI()
    test_app.add_middleware(RateLimitMiddleware, limiter=limiter)
    test_app.add_middleware(CorrelationIdMiddleware)

    user1_id = uuid4()
    user2_id = uuid4()
    notebook_id = uuid4()

    @test_app.post(f"/api/v1/notebooks/{notebook_id}/chat")
    def chat_endpoint():
        return {"answer": "Chat reply"}

    monkeypatch.setattr(settings, "RATE_LIMIT_CHAT", "1/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    token_user1 = create_access_token(str(user1_id))
    token_user2 = create_access_token(str(user2_id))

    client = TestClient(test_app)

    # User 1 performs request 1 -> OK
    res_u1_1 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token_user1}"},
    )
    assert res_u1_1.status_code == 200

    # User 1 performs request 2 -> 429
    res_u1_2 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token_user1}"},
    )
    assert res_u1_2.status_code == 429

    # User 2 sharing the same IP is NOT blocked
    res_u2_1 = client.post(
        f"/api/v1/notebooks/{notebook_id}/chat",
        headers={"Authorization": f"Bearer {token_user2}"},
    )
    assert res_u2_1.status_code == 200


def test_rate_limiting_disabled_via_settings(monkeypatch):
    limiter = InMemoryRateLimiter()

    test_app = FastAPI()
    test_app.add_middleware(RateLimitMiddleware, limiter=limiter)

    @test_app.post("/api/v1/auth/register")
    def register_endpoint():
        return {"status": "ok"}

    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_REGISTER", "1/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)

    client = TestClient(test_app)

    # When disabled, repeated requests all succeed
    for _ in range(5):
        res = client.post("/api/v1/auth/register")
        assert res.status_code == 200


def test_extract_client_key_jwt_security():
    """Verify authenticated rate limit keys strictly verify signatures and UUID subjects."""
    import jwt
    from datetime import datetime, timezone, timedelta
    from app.core.security import ALGORITHM

    valid_user_id = uuid4()
    valid_token = create_access_token(str(valid_user_id))

    # 1. Valid token yields user bucket
    scope_valid = {
        "type": "http",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"authorization", f"Bearer {valid_token}".encode("ascii"))],
    }
    assert (
        extract_client_key(scope_valid, "chat", ["127.0.0.1"])
        == f"chat:user:{str(valid_user_id)}"
    )

    # 2. Forged token with invalid signature falls back to IP bucket
    forged_token = jwt.encode(
        {"sub": str(uuid4()), "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        "wrong_secret_key_12345",
        algorithm=ALGORITHM,
    )
    scope_forged = {
        "type": "http",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"authorization", f"Bearer {forged_token}".encode("ascii"))],
    }
    assert (
        extract_client_key(scope_forged, "chat", ["127.0.0.1"])
        == "chat:ip:127.0.0.1"
    )

    # 3. Expired token falls back to IP bucket
    expired_token = jwt.encode(
        {"sub": str(uuid4()), "exp": datetime.now(timezone.utc) - timedelta(minutes=10)},
        settings.SECRET_KEY,
        algorithm=ALGORITHM,
    )
    scope_expired = {
        "type": "http",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"authorization", f"Bearer {expired_token}".encode("ascii"))],
    }
    assert (
        extract_client_key(scope_expired, "chat", ["127.0.0.1"])
        == "chat:ip:127.0.0.1"
    )

    # 4. Non-UUID subject in validly signed token falls back to IP bucket
    non_uuid_token = jwt.encode(
        {"sub": "admin_arbitrary_string", "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        settings.SECRET_KEY,
        algorithm=ALGORITHM,
    )
    scope_non_uuid = {
        "type": "http",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"authorization", f"Bearer {non_uuid_token}".encode("ascii"))],
    }
    assert (
        extract_client_key(scope_non_uuid, "chat", ["127.0.0.1"])
        == "chat:ip:127.0.0.1"
    )


def test_rate_limiter_concurrency():
    """Verify thread safety under concurrent requests: exactly max_requests allowed."""
    from concurrent.futures import ThreadPoolExecutor

    limiter = InMemoryRateLimiter()
    key = "concurrent_key"
    max_reqs = 5
    window = 60

    results = []

    def make_request():
        allowed, _ = limiter.check_rate_limit(key, max_requests=max_reqs, window_seconds=window)
        return allowed

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(make_request) for _ in range(25)]
        for f in futures:
            results.append(f.result())

    # Exactly 5 should be True, 20 should be False
    assert results.count(True) == 5
    assert results.count(False) == 20


def test_notes_write_rate_limiting_returns_429_with_headers(monkeypatch):
    assert settings.RATE_LIMIT_NOTES_WRITE == "30/minute"

    current_time = 2000.0
    limiter = InMemoryRateLimiter(time_func=lambda: current_time)

    test_app = FastAPI()
    test_app.add_middleware(RateLimitMiddleware, limiter=limiter)
    test_app.add_middleware(CorrelationIdMiddleware)

    user1_id = uuid4()
    user2_id = uuid4()
    notebook_id = uuid4()
    note_id = uuid4()

    @test_app.get(f"/api/v1/notebooks/{notebook_id}/notes")
    def list_notes_stub():
        return []

    @test_app.post(f"/api/v1/notebooks/{notebook_id}/notes")
    def create_note_stub():
        return {"id": str(note_id)}

    @test_app.patch(f"/api/v1/notebooks/{notebook_id}/notes/{note_id}")
    def update_nested_note_stub():
        return {"id": str(note_id)}

    @test_app.patch(f"/api/v1/notes/{note_id}")
    def update_flat_note_stub():
        return {"id": str(note_id)}

    monkeypatch.setattr(settings, "RATE_LIMIT_NOTES_WRITE", "2/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    headers_u1 = {"Authorization": f"Bearer {create_access_token(str(user1_id))}"}
    headers_u2 = {"Authorization": f"Bearer {create_access_token(str(user2_id))}"}
    client = TestClient(test_app)

    # Request 1 (POST) & Request 2 (nested PATCH) share notes_write user bucket -> 200
    assert (
        client.post(f"/api/v1/notebooks/{notebook_id}/notes", headers=headers_u1).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/notebooks/{notebook_id}/notes/{note_id}", headers=headers_u1
        ).status_code
        == 200
    )

    # Request 3 (flat PATCH) exceeds threshold -> 429 with Retry-After and X-Request-ID
    res_limited = client.patch(f"/api/v1/notes/{note_id}", headers=headers_u1)
    assert res_limited.status_code == 429
    assert int(res_limited.headers["Retry-After"]) > 0
    assert "X-Request-ID" in res_limited.headers
    body = res_limited.json()
    assert "Rate limit exceeded" in body["detail"]
    assert "request_id" in body

    # Reads and other users remain unaffected
    assert (
        client.get(f"/api/v1/notebooks/{notebook_id}/notes", headers=headers_u1).status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/notebooks/{notebook_id}/notes", headers=headers_u2).status_code
        == 200
    )

    # Advancing past sliding window unblocks user 1
    current_time += 61.0
    assert (
        client.post(f"/api/v1/notebooks/{notebook_id}/notes", headers=headers_u1).status_code
        == 200
    )


"""Unit tests for Redis-backed login rate limiting."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException, Request
from redis.exceptions import ConnectionError as RedisConnectionError

from barekat_cell_therapy.core import rate_limit


def _request(ip: str = "198.51.100.10") -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/auth/login",
            "query_string": b"",
            "headers": [],
            "client": (ip, 12345),
            "server": ("testserver", 80),
        }
    )


class FakeRedis:
    def __init__(self):
        self.buckets = {}
        self.keys = []

    def eval(self, script, numkeys, key, window_seconds):
        assert numkeys == 1
        self.keys.append(key)
        count, expires = self.buckets.get(key, (0, window_seconds))
        count += 1
        self.buckets[key] = (count, expires)
        return count, expires


def _settings(app_env="development"):
    return SimpleNamespace(
        app_env=app_env,
        secret_key="test-signing-key-that-is-long-enough",
        redis_url="redis://localhost:6379/0",
    )


def test_login_limiter_uses_redis_with_hmac_scoped_keys(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(rate_limit, "get_settings", lambda: _settings("production"))
    monkeypatch.setattr(rate_limit, "_redis_client", lambda: fake)

    for _ in range(rate_limit.LOGIN_IDENTITY_LIMIT):
        rate_limit.enforce_login_rate_limit(_request(), "Sensitive.User@example.test")

    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_login_rate_limit(_request(), "Sensitive.User@example.test")

    assert exc.value.status_code == 429
    assert int(exc.value.headers["Retry-After"]) > 0
    assert all("Sensitive.User@example.test" not in key for key in fake.keys)
    assert all("198.51.100.10" not in key for key in fake.keys)
    assert all(key.startswith("cellforge:auth-login:v1:") for key in fake.keys)


def test_login_limiter_applies_an_ip_wide_ceiling(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(rate_limit, "get_settings", lambda: _settings("production"))
    monkeypatch.setattr(rate_limit, "_redis_client", lambda: fake)

    for index in range(rate_limit.LOGIN_IP_LIMIT):
        rate_limit.enforce_login_rate_limit(_request(), f"user-{index}@example.test")

    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_login_rate_limit(_request(), "another-user@example.test")

    assert exc.value.status_code == 429


def test_local_fallback_expires_buckets_and_returns_remaining_ttl():
    rate_limit.reset_local_rate_limit_state()
    try:
        first = rate_limit._increment_local_bucket("test:bucket", 30, now=100.0)
        second = rate_limit._increment_local_bucket("test:bucket", 30, now=105.0)
        reset = rate_limit._increment_local_bucket("test:bucket", 30, now=131.0)
        assert first == (1, 30)
        assert second == (2, 25)
        assert reset == (1, 30)
    finally:
        rate_limit.reset_local_rate_limit_state()


def test_development_uses_local_fallback_when_redis_is_unavailable(monkeypatch):
    monkeypatch.setattr(rate_limit, "get_settings", lambda: _settings("development"))

    def unavailable():
        raise RedisConnectionError("redis is down")

    monkeypatch.setattr(rate_limit, "_redis_client", unavailable)
    rate_limit.reset_local_rate_limit_state()
    try:
        rate_limit.enforce_login_rate_limit(_request(), "dev@example.test")
        assert rate_limit._LOCAL_BUCKETS
    finally:
        rate_limit.reset_local_rate_limit_state()


def test_non_development_fails_closed_when_redis_is_unavailable(monkeypatch):
    monkeypatch.setattr(rate_limit, "get_settings", lambda: _settings("production"))

    def unavailable():
        raise RedisConnectionError("redis is down")

    monkeypatch.setattr(rate_limit, "_redis_client", unavailable)
    with pytest.raises(HTTPException) as exc:
        rate_limit.enforce_login_rate_limit(_request(), "prod@example.test")
    assert exc.value.status_code == 503


def test_development_redis_failure_uses_short_backoff(monkeypatch):
    monkeypatch.setattr(rate_limit, "get_settings", lambda: _settings("development"))
    calls = []

    def unavailable():
        calls.append(True)
        raise RedisConnectionError("redis is down")

    monkeypatch.setattr(rate_limit, "_redis_client", unavailable)
    rate_limit.reset_local_rate_limit_state()
    try:
        rate_limit.enforce_login_rate_limit(_request(), "first@example.test")
        rate_limit.enforce_login_rate_limit(_request(), "second@example.test")
        assert len(calls) == 1
        assert rate_limit._LOCAL_BUCKETS
    finally:
        rate_limit.reset_local_rate_limit_state()


def test_login_route_calls_rate_limit_before_password_verification(monkeypatch):
    from barekat_cell_therapy.api.routes import auth

    seen = []
    monkeypatch.setattr(
        auth,
        "enforce_login_rate_limit",
        lambda request, email: seen.append((request.client.host, email)),
    )
    db = Mock()
    db.query.return_value.filter.return_value.first.return_value = None
    payload = SimpleNamespace(email="not-found@example.test", password="irrelevant")

    with pytest.raises(HTTPException) as exc:
        auth.login(payload, _request("203.0.113.7"), db)

    assert exc.value.status_code == 401
    assert seen == [("203.0.113.7", "not-found@example.test")]

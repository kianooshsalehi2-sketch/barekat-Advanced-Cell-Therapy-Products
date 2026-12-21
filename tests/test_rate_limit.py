"""Unit tests for distributed authentication rate limiting."""

from types import SimpleNamespace

import pytest
import redis
from fastapi import HTTPException, Request

from barekat_cell_therapy.core import rate_limit


class FakeRedis:
    def __init__(self):
        self.values = {}

    def eval(self, script, key_count, key, window):
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    def delete(self, key):
        self.values.pop(key, None)


def make_request():
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "scheme": "http",
        "query_string": b"",
    })


def test_login_rate_limit_returns_429_after_five_attempts(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(
        rate_limit,
        "get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            secret_key="test-secret",
            redis_url="redis://localhost",
            app_env="development",
        ),
    )
    monkeypatch.setattr(rate_limit, "_redis_client", lambda _: fake)
    request = make_request()

    for _ in range(rate_limit.MAX_LOGIN_ATTEMPTS):
        rate_limit.enforce_login_rate_limit(request, "USER@example.org")

    with pytest.raises(HTTPException) as error:
        rate_limit.enforce_login_rate_limit(request, "user@example.org")
    assert error.value.status_code == 429
    assert error.value.headers["Retry-After"] == str(rate_limit.WINDOW_SECONDS)


def test_successful_login_clears_rate_limit_counter(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(
        rate_limit,
        "get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            secret_key="test-secret",
            redis_url="redis://localhost",
            app_env="development",
        ),
    )
    monkeypatch.setattr(rate_limit, "_redis_client", lambda _: fake)
    request = make_request()

    rate_limit.enforce_login_rate_limit(request, "user@example.org")
    _, key = rate_limit._login_rate_key(request, "user@example.org")
    assert fake.values[key] == 1

    rate_limit.clear_login_rate_limit(request, "user@example.org")
    assert key not in fake.values


def test_rate_limiter_fails_closed_when_redis_is_down_in_production(monkeypatch):
    monkeypatch.setattr(
        rate_limit,
        "get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            secret_key="test-secret",
            redis_url="redis://unavailable",
            app_env="production",
        ),
    )

    def unavailable(_):
        raise redis.ConnectionError("redis unavailable")

    monkeypatch.setattr(rate_limit, "_redis_client", unavailable)
    with pytest.raises(HTTPException) as error:
        rate_limit.enforce_login_rate_limit(make_request(), "user@example.org")
    assert error.value.status_code == 503

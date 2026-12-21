"""Unit tests for multi-dimensional Redis login rate limiting."""

from types import SimpleNamespace

import pytest
import redis
from fastapi import HTTPException, Request

from barekat_cell_therapy.core import rate_limit


class FakeRedis:
    def __init__(self):
        self.values = {}

    def eval(self, script, key_count, *args):
        keys = args[:key_count]
        window = args[key_count]
        assert window == rate_limit.WINDOW_SECONDS
        counts = []
        for key in keys:
            self.values[key] = self.values.get(key, 0) + 1
            counts.append(self.values[key])
        return counts

    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)


def make_request(client_ip: str = "127.0.0.1"):
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [],
        "client": (client_ip, 12345),
        "server": ("testserver", 80),
        "scheme": "http",
        "query_string": b"",
    })


def patch_settings(monkeypatch, app_env="development"):
    monkeypatch.setattr(
        rate_limit,
        "get_settings",
        lambda: SimpleNamespace(
            rate_limit_enabled=True,
            secret_key="test-secret",
            redis_url="redis://localhost",
            app_env=app_env,
        ),
    )


def test_pair_rate_limit_returns_429_after_five_attempts(monkeypatch):
    fake = FakeRedis()
    patch_settings(monkeypatch)
    monkeypatch.setattr(rate_limit, "_redis_client", lambda _: fake)
    request = make_request()

    for _ in range(rate_limit.MAX_LOGIN_ATTEMPTS_PAIR):
        rate_limit.enforce_login_rate_limit(request, "USER@example.org")

    with pytest.raises(HTTPException) as error:
        rate_limit.enforce_login_rate_limit(request, "user@example.org")
    assert error.value.status_code == 429
    assert error.value.headers["Retry-After"] == str(rate_limit.WINDOW_SECONDS)


def test_account_limit_applies_across_different_source_ips(monkeypatch):
    fake = FakeRedis()
    patch_settings(monkeypatch)
    monkeypatch.setattr(rate_limit, "_redis_client", lambda _: fake)

    for index in range(rate_limit.MAX_LOGIN_ATTEMPTS_ACCOUNT):
        rate_limit.enforce_login_rate_limit(
            make_request(f"192.0.2.{index + 1}"),
            "target@example.org",
        )

    with pytest.raises(HTTPException) as error:
        rate_limit.enforce_login_rate_limit(
            make_request("198.51.100.90"),
            "TARGET@example.org",
        )
    assert error.value.status_code == 429


def test_ip_limit_applies_across_different_accounts(monkeypatch):
    fake = FakeRedis()
    patch_settings(monkeypatch)
    monkeypatch.setattr(rate_limit, "_redis_client", lambda _: fake)
    request = make_request("203.0.113.7")

    for index in range(rate_limit.MAX_LOGIN_ATTEMPTS_IP):
        rate_limit.enforce_login_rate_limit(request, f"user-{index}@example.org")

    with pytest.raises(HTTPException) as error:
        rate_limit.enforce_login_rate_limit(request, "another-user@example.org")
    assert error.value.status_code == 429


def test_successful_login_clears_pair_and_account_but_not_shared_ip(monkeypatch):
    fake = FakeRedis()
    patch_settings(monkeypatch)
    monkeypatch.setattr(rate_limit, "_redis_client", lambda _: fake)
    request = make_request()

    rate_limit.enforce_login_rate_limit(request, "user@example.org")
    _, keys = rate_limit._login_rate_keys(request, "user@example.org")
    assert all(key in fake.values for key in keys)

    rate_limit.clear_login_rate_limit(request, "user@example.org")
    assert keys[0] not in fake.values
    assert keys[1] not in fake.values
    assert keys[2] in fake.values


def test_rate_limiter_fails_closed_when_redis_is_down_in_production(monkeypatch):
    patch_settings(monkeypatch, app_env="production")

    def unavailable(_):
        raise redis.ConnectionError("redis unavailable")

    monkeypatch.setattr(rate_limit, "_redis_client", unavailable)
    with pytest.raises(HTTPException) as error:
        rate_limit.enforce_login_rate_limit(make_request(), "user@example.org")
    assert error.value.status_code == 503

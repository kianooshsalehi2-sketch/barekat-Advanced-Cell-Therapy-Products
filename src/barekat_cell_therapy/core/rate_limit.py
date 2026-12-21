"""Redis-backed distributed rate limiting for authentication endpoints."""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

import redis
from fastapi import HTTPException, Request

from barekat_cell_therapy.core.config import get_settings

WINDOW_SECONDS = 900
MAX_LOGIN_ATTEMPTS = 5

_INCREMENT_WITH_TTL = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return count
"""


@lru_cache(maxsize=8)
def _redis_client(url: str) -> redis.Redis:
    return redis.Redis.from_url(
        url,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
        health_check_interval=30,
        decode_responses=True,
    )


def _login_rate_key(request: Request, email: str) -> tuple[str, str]:
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    normalized_email = email.strip().casefold()
    fingerprint = hmac.new(
        settings.secret_key.encode("utf-8"),
        f"{client_ip}\0{normalized_email}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return settings.redis_url, f"cellforge:login-rate:{fingerprint}"


def enforce_login_rate_limit(request: Request, email: str) -> None:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    redis_url, key = _login_rate_key(request, email)
    try:
        count = int(_redis_client(redis_url).eval(
            _INCREMENT_WITH_TTL, 1, key, WINDOW_SECONDS
        ))
    except redis.RedisError as exc:
        if settings.app_env in {"staging", "production"}:
            raise HTTPException(
                status_code=503,
                detail="Authentication protection is temporarily unavailable",
            ) from exc
        return
    if count > MAX_LOGIN_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts; retry after the rate-limit window",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )


def clear_login_rate_limit(request: Request, email: str) -> None:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    redis_url, key = _login_rate_key(request, email)
    try:
        _redis_client(redis_url).delete(key)
    except redis.RedisError:
        # Successful authentication must not fail because rate-limit cleanup failed.
        return

"""Redis-backed distributed authentication rate limiting.

Three independent windows prevent attackers from bypassing throttling by rotating either
email addresses or source IPs. Redis failure is fail-closed in Staging and Production.
"""

from __future__ import annotations

import hashlib
import hmac
from functools import lru_cache

import redis
from fastapi import HTTPException, Request

from barekat_cell_therapy.core.config import get_settings

WINDOW_SECONDS = 900
MAX_LOGIN_ATTEMPTS_PAIR = 5
MAX_LOGIN_ATTEMPTS_ACCOUNT = 10
MAX_LOGIN_ATTEMPTS_IP = 30

_INCREMENT_WITH_TTL = """
local counts = {}
for i = 1, #KEYS do
    local count = redis.call('INCR', KEYS[i])
    if count == 1 then
        redis.call('EXPIRE', KEYS[i], ARGV[1])
    end
    counts[i] = count
end
return counts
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


def _fingerprint(secret: bytes, value: str) -> str:
    return hmac.new(secret, value.encode("utf-8"), hashlib.sha256).hexdigest()


def _login_rate_keys(request: Request, email: str) -> tuple[str, tuple[str, str, str]]:
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    normalized_email = email.strip().casefold()
    secret = settings.secret_key.encode("utf-8")

    pair = _fingerprint(secret, f"pair\\0{client_ip}\\0{normalized_email}")
    account = _fingerprint(secret, f"account\\0{normalized_email}")
    ip = _fingerprint(secret, f"ip\\0{client_ip}")

    return settings.redis_url, (
        f"cellforge:login-rate:pair:{pair}",
        f"cellforge:login-rate:account:{account}",
        f"cellforge:login-rate:ip:{ip}",
    )


def enforce_login_rate_limit(request: Request, email: str) -> None:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return

    redis_url, keys = _login_rate_keys(request, email)
    try:
        counts = _redis_client(redis_url).eval(
            _INCREMENT_WITH_TTL,
            len(keys),
            *keys,
            WINDOW_SECONDS,
        )
        if not isinstance(counts, (list, tuple)) or len(counts) != 3:
            raise redis.RedisError("Redis returned an invalid login-rate-limit result")
        pair_count, account_count, ip_count = (int(count) for count in counts)
    except redis.RedisError as exc:
        if settings.app_env in {"staging", "production"}:
            raise HTTPException(
                status_code=503,
                detail="Authentication protection is temporarily unavailable",
            ) from exc
        return

    exceeded = (
        pair_count > MAX_LOGIN_ATTEMPTS_PAIR
        or account_count > MAX_LOGIN_ATTEMPTS_ACCOUNT
        or ip_count > MAX_LOGIN_ATTEMPTS_IP
    )
    if exceeded:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts; retry after the rate-limit window",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )


def clear_login_rate_limit(request: Request, email: str) -> None:
    """Clear account/pair counters after success; retain the shared IP bucket."""
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    redis_url, keys = _login_rate_keys(request, email)
    try:
        _redis_client(redis_url).delete(keys[0], keys[1])
    except redis.RedisError:
        # Successful authentication must not fail because cleanup failed.
        return

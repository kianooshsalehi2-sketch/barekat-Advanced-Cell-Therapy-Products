"""Redis-backed rate limiting for password authentication endpoints."""

from __future__ import annotations

import hashlib
import hmac
import logging
import threading
import time
from functools import lru_cache

from fastapi import HTTPException, Request, status
from redis import Redis
from redis.exceptions import RedisError

from barekat_cell_therapy.core.config import get_settings

logger = logging.getLogger(__name__)

# Bound expensive password-hash verification per source and per account/source pair.
LOGIN_IP_LIMIT = 60
LOGIN_IP_WINDOW_SECONDS = 60
LOGIN_IDENTITY_LIMIT = 10
LOGIN_IDENTITY_WINDOW_SECONDS = 15 * 60

_INCREMENT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
if count == 1 or ttl < 0 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""

_LOCAL_LOCK = threading.Lock()
_LOCAL_BUCKETS: dict[str, tuple[int, float]] = {}
_DEV_REDIS_BACKOFF_SECONDS = 5
_DEV_REDIS_RETRY_AT = 0.0


@lru_cache(maxsize=1)
def _redis_client() -> Redis:
    settings = get_settings()
    return Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
        health_check_interval=30,
        max_connections=16,
    )


def _digest(secret: str, value: str) -> str:
    return hmac.new(secret.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()


def _increment_local_bucket(key: str, window_seconds: int, now: float | None = None) -> tuple[int, int]:
    """Process-local development fallback; not used for staging or production."""
    current_time = time.monotonic() if now is None else now
    with _LOCAL_LOCK:
        bucket = _LOCAL_BUCKETS.get(key)
        if bucket is None or bucket[1] <= current_time:
            count, expires_at = 1, current_time + window_seconds
        else:
            count, expires_at = bucket[0] + 1, bucket[1]
        _LOCAL_BUCKETS[key] = (count, expires_at)

        if len(_LOCAL_BUCKETS) > 4096:
            expired = [item for item, (_, expiry) in _LOCAL_BUCKETS.items() if expiry <= current_time]
            for item in expired:
                _LOCAL_BUCKETS.pop(item, None)

        return count, max(1, int(expires_at - current_time + 0.999))


def _increment_bucket(key: str, window_seconds: int) -> tuple[int, int]:
    global _DEV_REDIS_RETRY_AT
    settings = get_settings()
    if settings.app_env == "development":
        with _LOCAL_LOCK:
            in_backoff = time.monotonic() < _DEV_REDIS_RETRY_AT
        if in_backoff:
            return _increment_local_bucket(key, window_seconds)

    try:
        count, ttl = _redis_client().eval(_INCREMENT_SCRIPT, 1, key, window_seconds)
        return int(count), max(1, int(ttl))
    except (RedisError, OSError, TimeoutError) as exc:
        if settings.app_env != "development":
            logger.error("auth_rate_limit_backend_unavailable", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication is temporarily unavailable",
            ) from exc
        with _LOCAL_LOCK:
            _DEV_REDIS_RETRY_AT = time.monotonic() + _DEV_REDIS_BACKOFF_SECONDS
        logger.warning("auth_rate_limit_redis_unavailable_using_development_fallback")
        return _increment_local_bucket(key, window_seconds)


def enforce_login_rate_limit(request: Request, email: str) -> None:
    """Apply shared per-IP and per-account/IP login limits before password hashing."""
    settings = get_settings()
    client_ip = request.client.host if request.client is not None else "unknown"
    normalized_email = email.strip().casefold()

    ip_digest = _digest(settings.secret_key, client_ip)
    identity_digest = _digest(settings.secret_key, f"{client_ip}\x00{normalized_email}")

    ip_count, ip_ttl = _increment_bucket(
        f"cellforge:auth-login:v1:ip:{ip_digest}",
        LOGIN_IP_WINDOW_SECONDS,
    )
    identity_count, identity_ttl = _increment_bucket(
        f"cellforge:auth-login:v1:identity-ip:{identity_digest}",
        LOGIN_IDENTITY_WINDOW_SECONDS,
    )

    if ip_count > LOGIN_IP_LIMIT or identity_count > LOGIN_IDENTITY_LIMIT:
        retry_after = max(
            ip_ttl if ip_count > LOGIN_IP_LIMIT else 0,
            identity_ttl if identity_count > LOGIN_IDENTITY_LIMIT else 0,
            1,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )


def reset_local_rate_limit_state() -> None:
    """Clear only the process-local development fallback (used by isolated tests)."""
    global _DEV_REDIS_RETRY_AT
    with _LOCAL_LOCK:
        _LOCAL_BUCKETS.clear()
        _DEV_REDIS_RETRY_AT = 0.0

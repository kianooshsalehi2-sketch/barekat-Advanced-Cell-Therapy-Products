"""Security middleware: shared rate limiting and browser-facing hardening."""
from __future__ import annotations

import hashlib
import hmac
from math import ceil
from time import monotonic

import structlog
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from barekat_cell_therapy.core.config import get_settings

logger = structlog.get_logger(__name__)

# Atomic fixed-window counter. Redis expires every key automatically.
_REDIS_INCREMENT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return {count, redis.call('TTL', KEYS[1])}
"""


class AuthRateLimitMiddleware(BaseHTTPMiddleware):
    """Apply per-IP limits; production/staging require a shared Redis backend."""

    AUTH_LIMITS = {
        "/auth/login": (10, 60),
        "/auth/register": (10, 60),
    }
    API_DEFAULT_LIMIT = (120, 60)
    BATCH_LIMIT = (10, 60)

    def __init__(self, app):
        super().__init__(app)
        # Development/test fallback only. Production uses Redis shared across replicas.
        self._windows: dict[tuple[str, str], tuple[float, int]] = {}
        self._request_count = 0

    @staticmethod
    def _client_key(request: Request) -> str:
        # Never trust X-Forwarded-For from an arbitrary client. The reverse proxy must
        # be configured to pass a verified peer address before proxy-aware support is added.
        peer = request.client.host if request.client else "unknown"
        secret = get_settings().secret_key.encode("utf-8")
        return hmac.new(secret, peer.encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _route_limit(path: str) -> tuple[int, int] | None:
        if path.endswith("/auth/login") or path.endswith("/auth/register"):
            return AuthRateLimitMiddleware.AUTH_LIMITS[path[path.rfind("/auth/"):]]
        if path.endswith("/simulations/batch"):
            return AuthRateLimitMiddleware.BATCH_LIMIT
        if path.startswith(get_settings().api_prefix.rstrip("/") + "/"):
            return AuthRateLimitMiddleware.API_DEFAULT_LIMIT
        return None

    def _check_local(
        self, path: str, client_key: str, limit: int, window_seconds: int, now: float
    ) -> tuple[bool, int]:
        key = (path, client_key)
        window_start, count = self._windows.get(key, (now, 0))
        if now - window_start >= window_seconds:
            window_start, count = now, 0
        if count >= limit:
            retry_after = max(1, ceil(window_seconds - (now - window_start)))
            return False, retry_after
        self._windows[key] = (window_start, count + 1)

        # Bound local fallback memory under spoofed/high-cardinality clients.
        self._request_count += 1
        if self._request_count % 256 == 0:
            cutoff = now - window_seconds
            self._windows = {
                item_key: value
                for item_key, value in self._windows.items()
                if value[0] >= cutoff
            }
        return True, 0

    async def dispatch(self, request: Request, call_next):
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return await call_next(request)

        policy = self._route_limit(request.url.path)
        if policy is None:
            return await call_next(request)

        limit, window_seconds = policy
        client_key = self._client_key(request)
        settings = get_settings()

        if settings.app_env in {"staging", "production"}:
            redis_client = getattr(request.app.state, "auth_rate_limit_redis", None)
            if redis_client is None:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Request protection is temporarily unavailable"},
                    headers={"Retry-After": "30"},
                )
            route_key = hashlib.sha256(request.url.path.encode("utf-8")).hexdigest()[:16]
            redis_key = f"cellforge:rate-limit:{route_key}:{client_key}"
            try:
                count, ttl = await redis_client.eval(
                    _REDIS_INCREMENT, 1, redis_key, window_seconds
                )
            except Exception as exc:
                logger.error("rate_limit_backend_unavailable", error_type=type(exc).__name__)
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Request protection is temporarily unavailable"},
                    headers={"Retry-After": "30"},
                )
            if int(count) > limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests"},
                    headers={"Retry-After": str(max(1, int(ttl)))},
                )
        else:
            allowed, retry_after = self._check_local(
                request.url.path, client_key, limit, window_seconds, monotonic()
            )
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests"},
                    headers={"Retry-After": str(retry_after)},
                )

        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Set conservative response headers without assuming TLS termination location."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

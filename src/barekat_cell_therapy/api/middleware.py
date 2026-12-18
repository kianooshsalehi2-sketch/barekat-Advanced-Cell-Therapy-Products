"""Security middleware: shared rate limiting and browser-facing hardening."""
from __future__ import annotations

import hashlib
import ipaddress
import hmac
from math import ceil
from time import monotonic

import structlog
from fastapi import Request
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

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


class AuthRateLimitMiddleware:
    """Apply rate limits as pure ASGI middleware without buffering downstream responses."""

    AUTH_LIMITS = {
        "/auth/login": (10, 60),
        "/auth/register": (10, 60),
        "/auth/challenge": (20, 60),
    }
    API_DEFAULT_LIMIT = (120, 60)
    BATCH_LIMIT = (10, 60)
    EVALUATION_LIMIT = (3, 60)

    def __init__(self, app):
        self.app = app
        # Development/test fallback only. Production uses Redis shared across replicas.
        self._windows: dict[tuple[str, str], tuple[float, int]] = {}
        self._request_count = 0

    @staticmethod
    def _client_ip(request: Request) -> str:
        """Resolve client IP only through explicitly trusted proxy CIDRs."""
        peer = request.client.host if request.client else "unknown"
        settings = get_settings()
        try:
            peer_ip = ipaddress.ip_address(peer)
        except ValueError:
            return peer

        trusted_networks = []
        for value in getattr(settings, "trusted_proxy_ips", "").split(","):
            if value.strip():
                try:
                    trusted_networks.append(ipaddress.ip_network(value.strip(), strict=False))
                except ValueError:
                    # Invalid deployment config must not expand the trust boundary.
                    return peer
        if not any(peer_ip in network for network in trusted_networks):
            return str(peer_ip)

        forwarded = request.headers.get("x-forwarded-for", "")
        if not forwarded:
            return str(peer_ip)
        try:
            chain = [ipaddress.ip_address(item.strip()) for item in forwarded.split(",")]
        except ValueError:
            return str(peer_ip)

        current = peer_ip
        for candidate in reversed(chain):
            if not any(current in network for network in trusted_networks):
                break
            current = candidate
        return str(current)

    @staticmethod
    def _client_key(request: Request) -> str:
        peer = AuthRateLimitMiddleware._client_ip(request)
        secret = get_settings().secret_key.encode("utf-8")
        return hmac.new(secret, peer.encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _route_policy(path: str) -> tuple[str, int, int] | None:
        if path.endswith("/auth/challenge"):
            limit, window = AuthRateLimitMiddleware.AUTH_LIMITS["/auth/challenge"]
            return "auth-challenge", limit, window
        if path.endswith("/auth/login"):
            limit, window = AuthRateLimitMiddleware.AUTH_LIMITS["/auth/login"]
            return "auth-login", limit, window
        if path.endswith("/auth/register"):
            limit, window = AuthRateLimitMiddleware.AUTH_LIMITS["/auth/register"]
            return "auth-register", limit, window
        if path.endswith("/simulations/batch"):
            limit, window = AuthRateLimitMiddleware.BATCH_LIMIT
            return "simulation-batch", limit, window
        if path.endswith("/ml/evaluate"):
            limit, window = AuthRateLimitMiddleware.EVALUATION_LIMIT
            return "model-evaluation", limit, window
        if path == "/metrics":
            return "metrics", 60, 60
        prefix = get_settings().api_prefix.rstrip("/")
        if not path.startswith(prefix + "/"):
            return None

        # Collapse resource identifiers into stable buckets so changing an ID cannot
        # evade limits by generating a new counter key for every URL.
        parts = path.rstrip("/").split("/")
        if (
            len(parts) == 5
            and parts[1] == "api"
            and parts[2] == "v1"
            and parts[3] in {"patients", "designs", "simulations", "jobs", "protocols"}
        ):
            bucket = f"{parts[3]}-resource"
        else:
            bucket = "api-default"
        limit, window = AuthRateLimitMiddleware.API_DEFAULT_LIMIT
        return bucket, limit, window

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

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        if request.method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        policy = self._route_policy(request.url.path)
        if policy is None:
            await self.app(scope, receive, send)
            return

        bucket, limit, window_seconds = policy
        client_key = self._client_key(request)
        settings = get_settings()

        # In developer workstations use the standard API budget; the tighter
        # expensive-evaluation budget is enforced in staging/production where
        # a shared Redis counter provides consistent limits across replicas.
        if bucket == "model-evaluation" and settings.app_env == "development":
            bucket, limit, window_seconds = (
                "api-default",
                *self.API_DEFAULT_LIMIT,
            )

        if settings.app_env in {"staging", "production"}:
            redis_client = getattr(request.app.state, "auth_rate_limit_redis", None)
            if redis_client is None:
                response = JSONResponse(
                    status_code=503,
                    content={"detail": "Request protection is temporarily unavailable"},
                    headers={"Retry-After": "30"},
                )
                await response(scope, receive, send)
                return
            route_key = hashlib.sha256(bucket.encode("utf-8")).hexdigest()[:16]
            redis_key = f"cellforge:rate-limit:{route_key}:{client_key}"
            try:
                count, ttl = await redis_client.eval(
                    _REDIS_INCREMENT, 1, redis_key, window_seconds
                )
            except Exception as exc:
                logger.error("rate_limit_backend_unavailable", error_type=type(exc).__name__)
                response = JSONResponse(
                    status_code=503,
                    content={"detail": "Request protection is temporarily unavailable"},
                    headers={"Retry-After": "30"},
                )
                await response(scope, receive, send)
                return
            if int(count) > limit:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests"},
                    headers={"Retry-After": str(max(1, int(ttl)))},
                )
                await response(scope, receive, send)
                return
        else:
            allowed, retry_after = self._check_local(
                bucket, client_key, limit, window_seconds, monotonic()
            )
            if not allowed:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests"},
                    headers={"Retry-After": str(retry_after)},
                )
                await response(scope, receive, send)
                return

        # Forward the original ASGI response stream untouched. In particular,
        # preserve FileResponse's http.response.pathsend/sendfile extension.
        await self.app(scope, receive, send)


class RequestBodyLimitMiddleware:
    """Reject oversized HTTP bodies before they reach JSON/Pydantic parsing."""

    def __init__(self, app, max_body_bytes: int = 1_048_576):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def _reject(
        self, send, status_code: int = 413, detail: str = "Request body too large"
    ) -> None:
        import json

        body = json.dumps({"detail": detail}, separators=(",", ":")).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_lengths = [
            value for name, value in scope.get("headers", [])
            if name.lower() == b"content-length"
        ]
        has_transfer_encoding = any(
            name.lower() == b"transfer-encoding"
            for name, _ in scope.get("headers", [])
        )
        # Ambiguous framing can enable request-smuggling differences between proxies
        # and the ASGI server. Reject duplicate Content-Length and CL+TE combinations.
        if len(content_lengths) > 1 or (content_lengths and has_transfer_encoding):
            await self._reject(send, status_code=400, detail="Invalid request framing")
            return

        content_length = None
        if content_lengths:
            raw_length = content_lengths[0]
            if not raw_length or not raw_length.isdigit():
                await self._reject(send, status_code=400, detail="Invalid Content-Length")
                return
            content_length = int(raw_length)
        if content_length is not None and content_length > self.max_body_bytes:
            await self._reject(send)
            return

        chunks: list[bytes] = []
        total = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self.max_body_bytes:
                await self._reject(send)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        remaining = list(chunks)

        async def replay_receive():
            if remaining:
                chunk = remaining.pop(0)
                return {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": bool(remaining),
                }
            # The request body has been replayed. Delegate subsequent reads to the
            # original ASGI receive callable so response implementations can observe
            # http.disconnect and cancel their disconnect-listener task. Returning an
            # endless empty http.request here can spin forever on static FileResponse.
            return await receive()

        await self.app(scope, replay_receive, send)


class SecurityHeadersMiddleware:
    """Set browser-facing headers as pure ASGI middleware, preserving file streaming."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        async def send_with_security_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                # API and dashboard resources are intended for same-origin use only.
                headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
                headers.setdefault(
                    "Permissions-Policy",
                    "camera=(), microphone=(), geolocation=()",
                )

                # The research console has no inline scripts or styles; enforce a strict
                # same-origin policy to reduce stored, reflected and DOM-based XSS impact.
                if path == "/dashboard" or path.startswith("/dashboard/"):
                    headers.setdefault(
                        "Content-Security-Policy",
                        "default-src 'self'; base-uri 'self'; object-src 'none'; "
                        "frame-ancestors 'none'; form-action 'self'; script-src 'self'; "
                        "style-src 'self'; connect-src 'self'; img-src 'self' data:; "
                        "font-src 'self'",
                    )

                settings = get_settings()
                api_prefix = settings.api_prefix.rstrip("/")
                api_root = "/" + api_prefix.strip("/").split("/", 1)[0]
                api_namespace = path == api_root or path.startswith(api_root + "/")
                metrics_path = path == "/metrics"
                # Include API namespace roots and all error responses. ZAP found that the
                # bare /, /api and /api/v1 404s were otherwise cacheable even though the
                # versioned API payloads already carried no-store.
                if api_namespace or metrics_path or message["status"] >= 400:
                    headers["Cache-Control"] = "no-store, private"
                    headers["Pragma"] = "no-cache"
                    if api_namespace or metrics_path:
                        vary_values = [
                            value.strip()
                            for value in headers.get("Vary", "").split(",")
                            if value.strip()
                        ]
                        if not any(value.lower() == "authorization" for value in vary_values):
                            vary_values.append("Authorization")
                        headers["Vary"] = ", ".join(vary_values)

            # Do not consume, buffer, or rewrite http.response.body/pathsend messages.
            await send(message)

        await self.app(scope, receive, send_with_security_headers)

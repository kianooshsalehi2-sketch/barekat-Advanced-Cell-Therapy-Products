"""Best-effort per-process rate limiting for authentication endpoints.

For multi-replica deployments, replace the in-memory counters with a shared Redis
backend before exposure to the public internet.
"""
from collections import defaultdict
from time import monotonic

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class AuthRateLimitMiddleware(BaseHTTPMiddleware):
    """Fixed-window IP rate limits on login and registration."""

    LIMITS = {
        "/api/v1/auth/login": (10, 60),
        "/api/v1/auth/register": (10, 60),
    }

    def __init__(self, app):
        super().__init__(app)
        self._windows = defaultdict(list)

    async def dispatch(self, request: Request, call_next):
        limit_config = self.LIMITS.get(request.url.path)
        if request.method != "POST" or limit_config is None:
            return await call_next(request)

        limit, window_seconds = limit_config
        client = request.client.host if request.client else "unknown"
        now = monotonic()
        key = (request.url.path, client)
        events = [stamp for stamp in self._windows[key] if now - stamp < window_seconds]
        if len(events) >= limit:
            retry_after = max(1, int(window_seconds - (now - events[0])))
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests"},
                headers={"Retry-After": str(retry_after)},
            )
        events.append(now)
        self._windows[key] = events
        return await call_next(request)

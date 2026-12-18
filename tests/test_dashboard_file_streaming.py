"""Regression test for streamed dashboard files through ASGI security middleware."""

import asyncio

from starlette.responses import FileResponse

from barekat_cell_therapy.api.middleware import (
    AuthRateLimitMiddleware,
    SecurityHeadersMiddleware,
)


def test_file_response_pathsend_is_preserved_by_dashboard_middleware(tmp_path):
    asset = tmp_path / "research-console.js"
    asset.write_text("console.log('CellForge');", encoding="utf-8")
    messages = []

    async def terminal_app(scope, receive, send):
        response = FileResponse(asset, media_type="application/javascript")
        await response(scope, receive, send)

    app = AuthRateLimitMiddleware(SecurityHeadersMiddleware(terminal_app))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/dashboard/research-console.js",
        "raw_path": b"/dashboard/research-console.js",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"localhost")],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
        "extensions": {"http.response.pathsend": {}},
        "state": {},
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))

    start = next(item for item in messages if item["type"] == "http.response.start")
    streamed = next(item for item in messages if item["type"] == "http.response.pathsend")
    headers = dict(start["headers"])
    assert start["status"] == 200
    assert headers[b"content-length"] == str(asset.stat().st_size).encode("ascii")
    assert headers[b"content-type"].startswith(b"application/javascript")
    assert headers[b"x-content-type-options"] == b"nosniff"
    assert headers[b"x-frame-options"] == b"DENY"
    assert b"content-security-policy" in headers
    assert streamed["path"] == str(asset)
    assert not any(
        item["type"] == "http.response.body" and item.get("body") == b""
        for item in messages
    )

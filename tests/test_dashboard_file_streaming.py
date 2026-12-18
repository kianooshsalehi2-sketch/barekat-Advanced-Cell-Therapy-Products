"""Regression test for streamed dashboard files through the full ASGI middleware chain."""

import asyncio

from starlette.responses import FileResponse

from barekat_cell_therapy.api.middleware import (
    AuthRateLimitMiddleware,
    RequestBodyLimitMiddleware,
    SecurityHeadersMiddleware,
)


def test_file_response_pathsend_is_preserved_through_full_middleware_chain(tmp_path):
    asset = tmp_path / "research-console.js"
    asset.write_text("console.log('CellForge');", encoding="utf-8")
    messages = []
    request_messages = [
        {"type": "http.request", "body": b"", "more_body": False},
        {"type": "http.disconnect"},
    ]

    async def terminal_app(scope, receive, send):
        response = FileResponse(asset, media_type="application/javascript")
        await response(scope, receive, send)

    # Match the order in create_app: security headers -> body limit -> rate limit.
    app = SecurityHeadersMiddleware(
        RequestBodyLimitMiddleware(AuthRateLimitMiddleware(terminal_app))
    )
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
        if request_messages:
            return request_messages.pop(0)
        return {"type": "http.disconnect"}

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
    # ASGI 2.4 pathsend does not need to listen for request disconnect.
    assert request_messages == [{"type": "http.disconnect"}]


def test_replay_receive_forwards_disconnect_after_request_body_is_replayed():
    from barekat_cell_therapy.api.middleware import RequestBodyLimitMiddleware

    request_messages = [
        {"type": "http.request", "body": b"payload", "more_body": False},
        {"type": "http.disconnect"},
    ]

    async def receive():
        return request_messages.pop(0)

    async def send(message):
        return None

    async def app(scope, replay_receive, send):
        first = await replay_receive()
        second = await replay_receive()
        assert first == {
            "type": "http.request",
            "body": b"payload",
            "more_body": False,
        }
        assert second == {"type": "http.disconnect"}

    middleware = RequestBodyLimitMiddleware(app)

    async def run():
        await middleware(
            {
                "type": "http",
                "method": "GET",
                "headers": [],
                "extensions": {},
            },
            receive,
            send,
        )

    asyncio.run(run())

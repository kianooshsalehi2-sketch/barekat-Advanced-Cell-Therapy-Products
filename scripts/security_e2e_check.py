"""Black-box security checks against the running staging API."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


BASE = os.environ.get("CELLFORGE_BASE_URL", "http://127.0.0.1:8000")
ADMIN_TOKEN = os.environ["CELLFORGE_ADMIN_TOKEN"]
ADMIN_EMAIL = os.environ["CELLFORGE_ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["CELLFORGE_ADMIN_PASSWORD"]
RUN_ID = os.environ["CELLFORGE_SMOKE_ID"]


def request(path: str, *, method: str = "GET", payload: dict | None = None,
            token: str | None = None) -> tuple[int, dict[str, str], bytes]:
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers.items()), error.read()


# Operational metrics are available to admins but not anonymous users or viewers.
status, _, _ = request("/metrics")
assert status == 401, ("anonymous metrics access", status)
status, _, _ = request("/metrics", token=ADMIN_TOKEN)
assert status == 200, ("admin metrics access", status)

# A viewer must not access the research model registry or operational metrics.
viewer_email = f"cellforge-viewer-{RUN_ID}@example.test"
status, _, body = request(
    "/api/v1/auth/register",
    method="POST",
    payload={"email": viewer_email, "password": ADMIN_PASSWORD, "role": "viewer"},
    token=ADMIN_TOKEN,
)
assert status == 201, ("viewer registration", status, body.decode("utf-8", "replace"))
status, _, body = request(
    "/api/v1/auth/login",
    method="POST",
    payload={"email": viewer_email, "password": ADMIN_PASSWORD},
)
assert status == 200, ("viewer login", status, body.decode("utf-8", "replace"))
viewer_token = json.loads(body)["access_token"]
status, _, _ = request("/api/v1/ml/registry", token=viewer_token)
assert status == 403, ("viewer registry access", status)
status, _, _ = request("/metrics", token=viewer_token)
assert status == 403, ("viewer metrics access", status)
status, _, _ = request("/api/v1/audit/", token=viewer_token)
assert status == 403, ("viewer audit access", status)

# A failed login must be recorded with a generic reason, not the submitted PII/secrets.
failed_email = f"nonexistent-{RUN_ID}@example.test"
status, _, _ = request(
    "/api/v1/auth/login",
    method="POST",
    payload={"email": failed_email, "password": "intentionally-wrong-credential"},
)
assert status == 401, ("failed login status", status)
status, _, body = request("/api/v1/audit/", token=ADMIN_TOKEN)
assert status == 200, ("admin audit read", status)
audit_rows = json.loads(body)
failed_events = [row for row in audit_rows if row["action"] == "auth.login_failed"]
assert failed_events, "failed login event was not persisted"
serialized_events = json.dumps(failed_events)
assert failed_email not in serialized_events
assert "intentionally-wrong-credential" not in serialized_events

# One admin login happened before this script, followed by viewer login and failed login:
# seven more accepted requests should reach the 10/minute boundary; the next must be denied.
for attempt in range(7):
    status, _, _ = request(
        "/api/v1/auth/login",
        method="POST",
        payload={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert status == 200, ("allowed login attempt", attempt, status)

status, headers, body = request(
    "/api/v1/auth/login",
    method="POST",
    payload={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
)
assert status == 429, ("rate-limit response", status, body.decode("utf-8", "replace"))
assert any(name.lower() == "retry-after" for name in headers), "429 response omitted Retry-After"

print(
    "STAGING SECURITY E2E PASS: admin/viewer RBAC, metrics protection, "
    "sanitized failed-login audit, Redis-backed rate limit."
)

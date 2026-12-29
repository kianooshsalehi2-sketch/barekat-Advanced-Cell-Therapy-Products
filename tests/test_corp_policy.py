"""Regression tests for the Cross-Origin-Resource-Policy response header."""

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.middleware import SecurityHeadersMiddleware


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/v1/health/live")
    def health():
        return {"status": "ok"}

    @app.get("/dashboard")
    def dashboard():
        return {"dashboard": True}

    @app.get("/api/v1/custom-policy")
    def custom_policy(response: Response):
        response.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
        return {"ok": True}

    return TestClient(app)


def test_api_responses_set_same_origin_corp_policy():
    response = _client().get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"


def test_dashboard_responses_set_same_origin_corp_policy():
    response = _client().get("/dashboard")
    assert response.status_code == 200
    assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"


def test_explicit_route_corp_policy_is_not_overwritten():
    response = _client().get("/api/v1/custom-policy")
    assert response.status_code == 200
    assert response.headers["Cross-Origin-Resource-Policy"] == "cross-origin"


def test_api_namespace_roots_and_error_responses_are_not_cacheable():
    client = _client()
    for path in ("/", "/api", "/api/v1"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.headers["Cache-Control"] == "no-store, private"
        assert response.headers["Pragma"] == "no-cache"
    for path in ("/api", "/api/v1"):
        response = client.get(path)
        assert "authorization" not in response.headers.get("Vary", "").lower()


def test_versioned_api_payloads_remain_non_storable():
    response = _client().get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store, private"
    assert "authorization" not in response.headers.get("Vary", "").lower()

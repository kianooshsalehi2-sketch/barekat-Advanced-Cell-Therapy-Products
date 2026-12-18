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

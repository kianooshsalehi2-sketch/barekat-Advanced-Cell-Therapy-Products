"""Security regression tests for rate limiting, token integrity and deployment guards."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware
from barekat_cell_therapy.core.config import Settings
from barekat_cell_therapy.core.security import TokenDecodeError, verify_access_token


def test_auth_rate_limit_returns_429_and_retry_after():
    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.post("/api/v1/auth/login")
    def login():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/v1/auth/login").status_code == 200
    limited = client.post("/api/v1/auth/login")
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert limited.json() == {"detail": "Too many requests"}


def test_rate_limit_does_not_apply_to_non_auth_paths():
    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.post("/api/v1/therapy/plan")
    def plan():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(15):
        assert client.post("/api/v1/therapy/plan").status_code == 200


def test_jwt_signature_tampering_is_rejected(monkeypatch):
    from barekat_cell_therapy.core import security

    settings = Settings(secret_key="s" * 40)
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    token = jwt.encode(
        {"sub": "USR_1", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        settings.secret_key,
        algorithm="HS256",
    )
    tampered = token[:-1] + ("a" if token[-1] != "a" else "b")
    with pytest.raises(TokenDecodeError):
        verify_access_token(tampered)


def test_deployment_rejects_default_secret_and_disabled_auth():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(app_env="production", secret_key="barekat-cell-therapy-dev-secret-change-me",
                 auth_required=True, bootstrap_admin_token="b" * 40)


def test_staging_rejects_disabled_auth_and_debug():
    with pytest.raises(ValueError, match="AUTH_REQUIRED"):
        Settings(app_env="staging", secret_key="s" * 40, auth_required=False,
                 bootstrap_admin_token="b" * 40)
    with pytest.raises(ValueError, match="DEBUG"):
        Settings(app_env="staging", secret_key="s" * 40, auth_required=True, debug=True,
                 bootstrap_admin_token="b" * 40)

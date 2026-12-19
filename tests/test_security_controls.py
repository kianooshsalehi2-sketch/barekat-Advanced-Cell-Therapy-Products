"""Adversarial regression coverage for authentication and security middleware."""
import asyncio
import base64
import json
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from barekat_cell_therapy.core.config import Settings
from barekat_cell_therapy.core.security import TokenDecodeError, verify_access_token


def _bypass_human_challenge_for_direct_auth_unit_test(monkeypatch, auth):
    async def allow_challenge(*args, **kwargs):
        return None

    monkeypatch.setattr(auth, "_verify_human_challenge", allow_challenge)
    monkeypatch.setattr(
        auth.anyio.from_thread,
        "run",
        lambda function, *args: asyncio.run(function(*args)),
    )


def _valid_staging_settings(**overrides):
    redis_password = secrets.token_urlsafe(40)
    database_password = secrets.token_urlsafe(40)
    values = {
        "app_env": "staging",
        "secret_key": secrets.token_urlsafe(48),
        "auth_required": True,
        "debug": False,
        "bootstrap_admin_token": secrets.token_urlsafe(48),
        "audit_log_enabled": True,
        "phi_encryption_enabled": True,
        "phi_encryption_active_key_id": "test-1",
        "phi_encryption_keys_json": json.dumps({
            "test-1": base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        }),
        "access_token_expire_minutes": 60,
        "storage_backend": "s3",
        "s3_access_key": "cellforge-minio-test",
        "s3_secret_key": secrets.token_urlsafe(48),
        "database_url": (
            "postgresql+psycopg2://cellforge:"
            f"{database_password}@postgres:5432/cellforge"
        ),
        "redis_url": f"redis://:{redis_password}@redis:6379/0",
        "celery_broker_url": f"redis://:{redis_password}@redis:6379/1",
        "celery_result_backend": f"redis://:{redis_password}@redis:6379/2",
    }
    values.update(overrides)
    return Settings(**values)

def _valid_production_settings_values():
    values = _valid_staging_settings().model_dump()
    values["app_env"] = "production"
    values["s3_endpoint"] = "https://s3.cellforge.example"
    values["s3_use_iam_role"] = True
    values["s3_access_key"] = ""
    values["s3_secret_key"] = ""
    values["audit_worm_enabled"] = True
    values["audit_worm_bucket"] = "cellforge-audit-worm"
    values["audit_worm_region"] = "eu-central-1"
    values["audit_worm_kms_key_id"] = "arn:aws:kms:eu-central-1:123456789012:key/abcdef01-2345-6789-abcd-ef0123456789"
    values["audit_worm_hmac_key"] = secrets.token_urlsafe(48)
    values["audit_worm_retention_days"] = 3650
    values["phi_encryption_provider"] = "aws_kms"
    values["phi_encryption_active_key_id"] = ""
    values["phi_encryption_keys_json"] = ""
    values["phi_encryption_legacy_keys_json"] = ""
    values["phi_encryption_migration_complete"] = True
    values["phi_kms_key_id"] = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"
    values["phi_kms_region"] = "eu-central-1"
    values["database_url"] += "?sslmode=verify-full"
    values["redis_url"] = values["redis_url"].replace("redis://", "rediss://", 1)
    values["celery_broker_url"] = values["celery_broker_url"].replace("redis://", "rediss://", 1)
    values["celery_result_backend"] = values["celery_result_backend"].replace("redis://", "rediss://", 1)
    return values


def test_production_settings_require_tls_for_database_redis_and_object_storage():
    assert Settings(**_valid_production_settings_values()).app_env == "production"

    values = _valid_production_settings_values()
    values["database_url"] = values["database_url"].replace("?sslmode=verify-full", "")
    with pytest.raises(ValueError, match="sslmode"):
        Settings(**values)

    values = _valid_production_settings_values()
    values["redis_url"] = values["redis_url"].replace("rediss://", "redis://", 1)
    with pytest.raises(ValueError, match="rediss"):
        Settings(**values)

    values = _valid_production_settings_values()
    values["s3_endpoint"] = "http://s3.cellforge.example"
    with pytest.raises(ValueError, match="S3_ENDPOINT"):
        Settings(**values)


def test_production_requires_aws_kms_and_rejects_static_keyrings():
    values = _valid_production_settings_values()

    static_provider = {**values, "phi_encryption_provider": "static"}
    with pytest.raises(ValueError, match="PHI_ENCRYPTION_PROVIDER"):
        Settings(**static_provider)

    missing_key = {**values, "phi_kms_key_id": ""}
    with pytest.raises(ValueError, match="PHI_KMS_KEY_ID"):
        Settings(**missing_key)

    wrong_region = {**values, "phi_kms_region": "us-east-1"}
    with pytest.raises(ValueError, match="PHI_KMS_KEY_ID"):
        Settings(**wrong_region)

    active_static_key = {
        **values,
        "phi_encryption_keys_json": json.dumps({
            "key-a": base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        }),
    }
    with pytest.raises(ValueError, match="PHI_ENCRYPTION_KEYS_JSON"):
        Settings(**active_static_key)


def test_production_kms_requires_explicit_legacy_migration_state():
    values = _valid_production_settings_values()

    incomplete = {**values, "phi_encryption_migration_complete": False}
    with pytest.raises(ValueError, match="PHI_ENCRYPTION_MIGRATION_COMPLETE"):
        Settings(**incomplete)

    legacy = {
        **values,
        "phi_encryption_legacy_keys_json": json.dumps({
            "legacy-a": base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        }),
        "phi_encryption_migration_complete": False,
    }
    assert Settings(**legacy).phi_encryption_provider == "aws_kms"

    contradictory = {**legacy, "phi_encryption_migration_complete": True}
    with pytest.raises(ValueError, match="PHI_ENCRYPTION_MIGRATION_COMPLETE"):
        Settings(**contradictory)


def test_production_settings_reject_public_registration():
    values = _valid_production_settings_values()
    values["registration_enabled"] = True
    with pytest.raises(ValueError, match="REGISTRATION_ENABLED"):
        Settings(**values)


def test_settings_ignore_compose_only_dotenv_variables(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        chr(10).join(
            [
                "APP_ENV=development",
                "POSTGRES_USER=compose_only_user",
                "POSTGRES_PASSWORD=compose_only_password",
                "MINIO_ROOT_USER=compose_only_minio",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)
    assert settings.app_env == "development"
    assert not hasattr(settings, "postgres_password")
    assert not hasattr(settings, "minio_root_user")


def test_auth_rate_limit_returns_429_and_retry_after():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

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


def test_general_api_rate_limit_applies_to_reads_and_writes():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.get("/api/v1/resource")
    def read_resource():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(120):
        assert client.get("/api/v1/resource").status_code == 200
    assert client.get("/api/v1/resource").status_code == 429


def test_batch_endpoint_has_stricter_limit():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.post("/api/v1/simulations/batch")
    def batch():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/v1/simulations/batch").status_code == 200
    assert client.post("/api/v1/simulations/batch").status_code == 429


def test_shared_redis_rate_limit_enforces_limit_across_requests(monkeypatch):
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            app_env="staging", secret_key="s" * 48, api_prefix="/api/v1"
        ),
    )

    class FakeRedis:
        def __init__(self):
            self.counts = {}

        async def eval(self, script, key_count, key, window):
            self.counts[key] = self.counts.get(key, 0) + 1
            return [self.counts[key], window]

    app = FastAPI()
    app.state.auth_rate_limit_redis = FakeRedis()
    app.add_middleware(middleware.AuthRateLimitMiddleware)

    @app.post("/api/v1/auth/login")
    def login():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/v1/auth/login").status_code == 200
    limited = client.post("/api/v1/auth/login")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


def test_production_rate_limit_fails_closed_when_redis_missing(monkeypatch):
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            app_env="production", secret_key="s" * 48, api_prefix="/api/v1"
        ),
    )
    app = FastAPI()
    app.add_middleware(middleware.AuthRateLimitMiddleware)

    @app.post("/api/v1/auth/login")
    def login():
        return {"ok": True}

    response = TestClient(app).post("/api/v1/auth/login")
    assert response.status_code == 503
    assert response.json() == {"detail": "Request protection is temporarily unavailable"}


def test_production_rate_limit_fails_closed_when_redis_errors(monkeypatch):
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            app_env="staging", secret_key="s" * 48, api_prefix="/api/v1"
        ),
    )

    class BrokenRedis:
        async def eval(self, *args, **kwargs):
            raise OSError("private infrastructure diagnostic")

    app = FastAPI()
    app.state.auth_rate_limit_redis = BrokenRedis()
    app.add_middleware(middleware.AuthRateLimitMiddleware)

    @app.post("/api/v1/auth/login")
    def login():
        return {"ok": True}

    response = TestClient(app).post("/api/v1/auth/login")
    assert response.status_code == 503
    assert "private infrastructure diagnostic" not in response.text


def test_non_api_path_is_not_rate_limited():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.get("/health-probe")
    def health():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(150):
        assert client.get("/health-probe").status_code == 200


def test_security_response_headers_are_set():
    from barekat_cell_therapy.api.middleware import SecurityHeadersMiddleware

    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    def health():
        return {"ok": True}

    response = TestClient(app).get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "geolocation=()" in response.headers["Permissions-Policy"]


def test_jwt_signature_tampering_is_rejected(monkeypatch):
    from barekat_cell_therapy.core import security

    settings = Settings(secret_key="s" * 40)
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    token = jwt.encode(
        {"sub": "USR_1", "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
         "iat": datetime.now(timezone.utc)},
        settings.secret_key,
        algorithm="HS256",
    )
    header, payload, _signature = token.split(".")
    tampered = f"{header}.{payload}.invalid-signature"
    with pytest.raises(TokenDecodeError):
        verify_access_token(tampered)


def test_deployment_rejects_default_secret_and_disabled_auth():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        _valid_staging_settings(secret_key="barekat-cell-therapy-dev-secret-change-me")
    with pytest.raises(ValueError, match="AUTH_REQUIRED"):
        _valid_staging_settings(auth_required=False)
    with pytest.raises(ValueError, match="DEBUG"):
        _valid_staging_settings(debug=True)


def test_deployment_requires_audit_log_and_short_token_lifetime():
    with pytest.raises(ValueError, match="AUDIT_LOG_ENABLED"):
        _valid_staging_settings(audit_log_enabled=False)
    with pytest.raises(ValueError, match="ACCESS_TOKEN_EXPIRE_MINUTES"):
        _valid_staging_settings(access_token_expire_minutes=480)


def test_deployment_rejects_default_s3_and_database_credentials():
    with pytest.raises(ValueError, match="S3_ACCESS_KEY"):
        _valid_staging_settings(s3_access_key="barekat")
    with pytest.raises(ValueError, match="S3_ACCESS_KEY"):
        _valid_staging_settings(s3_secret_key="barekatsecret")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        _valid_staging_settings(
            database_url="postgresql+psycopg2://barekat:barekat@localhost/db"
        )
    with pytest.raises(ValueError, match="DATABASE_URL"):
        _valid_staging_settings(
            database_url="postgresql+psycopg2://cellforge:short@postgres/db"
        )
    with pytest.raises(ValueError, match="REDIS_URL"):
        _valid_staging_settings(redis_url="redis://redis:6379/0")
    with pytest.raises(ValueError, match="CELERY_BROKER_URL"):
        _valid_staging_settings(celery_broker_url="redis://redis:6379/1")
    with pytest.raises(ValueError, match="CELERY_RESULT_BACKEND"):
        _valid_staging_settings(celery_result_backend="redis://redis:6379/2")
    with pytest.raises(ValueError, match="STORAGE_BACKEND"):
        _valid_staging_settings(storage_backend="local")


def test_rbac_uses_database_role_not_untrusted_jwt_claim(monkeypatch):
    from barekat_cell_therapy.core import rbac

    database_user = SimpleNamespace(user_id="USR_1", is_active=True, role="viewer")

    class FakeQuery:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return database_user

    class FakeDB:
        def query(self, model):
            return FakeQuery()

    monkeypatch.setattr(
        rbac,
        "verify_access_token",
        lambda token: {"sub": "USR_1", "role": "admin"},
    )
    resolved = rbac._resolve_active_user("valid-signature-token", FakeDB())
    assert resolved.role == "viewer"
    with pytest.raises(HTTPException) as exc:
        rbac.require_role("scientist")(resolved)
    assert exc.value.status_code == 403


def test_inactive_database_account_is_rejected(monkeypatch):
    from barekat_cell_therapy.core import rbac

    class InactiveUser:
        user_id = "USR_2"
        is_active = False
        role = "admin"

    class FakeQuery:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return InactiveUser()

    class FakeDB:
        def query(self, model):
            return FakeQuery()

    monkeypatch.setattr(
        rbac,
        "verify_access_token",
        lambda token: {"sub": "USR_2", "role": "admin"},
    )
    with pytest.raises(HTTPException) as exc:
        rbac._resolve_active_user("valid-signature-token", FakeDB())
    assert exc.value.status_code == 401


def test_audit_detail_drops_identifying_and_secret_fields():
    from barekat_cell_therapy.services.audit import _safe_detail

    safe = _safe_detail(
        {
            "reason": "invalid_credentials",
            "patient_name": "Sensitive Patient",
            "email": "person@example.test",
            "password": "do-not-store",
            "access_token": "do-not-store",
            "model_version": "v2",
            "count": 3,
        }
    )
    assert safe == {
        "reason": "invalid_credentials",
        "model_version": "v2",
        "count": 3,
    }


def test_non_debug_app_does_not_publish_openapi_or_docs():
    from barekat_cell_therapy.api.main import create_app

    app = create_app()
    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None
    response = TestClient(app).get("/openapi.json")
    assert response.status_code == 404


def test_unhandled_exception_does_not_leak_details_to_client():
    from barekat_cell_therapy.api.main import create_app

    app = create_app()

    @app.get("/api/v1/test-secret-error")
    def fail():
        raise RuntimeError("PHI-SECRET-CANARY-DO-NOT-EXPOSE")

    response = TestClient(app, raise_server_exceptions=False).get(
        "/api/v1/test-secret-error"
    )
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "PHI-SECRET-CANARY-DO-NOT-EXPOSE" not in response.text


def test_metrics_endpoint_requires_authenticated_scientist_role(monkeypatch):
    from barekat_cell_therapy.api.main import create_app
    from barekat_cell_therapy.core.config import get_settings

    monkeypatch.setattr(get_settings(), "auth_required", True)
    response = TestClient(create_app()).get("/metrics")
    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_unknown_login_uses_dummy_password_verifier(monkeypatch):
    from barekat_cell_therapy.api.routes import auth
    from barekat_cell_therapy.schemas import UserLogin

    checked_hashes = []

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return None

    class FakeDB:
        def query(self, model):
            return Query()

    def verify_spy(password, password_hash):
        checked_hashes.append(password_hash)
        return False

    padding = []
    monkeypatch.setattr(auth, "verify_password", verify_spy)
    monkeypatch.setattr(auth, "burn_password_work", lambda password, iterations: padding.append(iterations))
    monkeypatch.setattr(auth, "write_audit", lambda *args, **kwargs: None)
    _bypass_human_challenge_for_direct_auth_unit_test(monkeypatch, auth)

    with pytest.raises(HTTPException) as exc:
        auth.login(UserLogin(email="unknown@example.test", password="wrong-password"), None, FakeDB())

    assert exc.value.status_code == 401
    assert checked_hashes == [auth._DUMMY_PASSWORD_HASH]
    assert padding == [400_000]


def test_wrong_password_for_existing_account_is_not_double_hashed(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api.routes import auth
    from barekat_cell_therapy.schemas import UserLogin

    stored_hash = "pbkdf2_sha256$600000$stored-salt$" + "a" * 64
    account = SimpleNamespace(
        hashed_password=stored_hash, is_active=True, user_id="USR_TEST", role="viewer"
    )
    checked_hashes = []

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return account

    class FakeDB:
        def query(self, model):
            return Query()

    padding = []
    monkeypatch.setattr(auth, "verify_password",
                        lambda password, value: checked_hashes.append(value) or False)
    monkeypatch.setattr(auth, "burn_password_work", lambda password, iterations: padding.append(iterations))
    monkeypatch.setattr(auth, "write_audit", lambda *args, **kwargs: None)
    _bypass_human_challenge_for_direct_auth_unit_test(monkeypatch, auth)

    with pytest.raises(HTTPException) as exc:
        auth.login(UserLogin(email="existing@example.test", password="wrong-password"), None, FakeDB())

    assert exc.value.status_code == 401
    assert checked_hashes == [stored_hash]
    assert padding == [400_000]


def test_malformed_stored_hash_uses_dummy_timing_padding(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api.routes import auth
    from barekat_cell_therapy.schemas import UserLogin

    account = SimpleNamespace(
        hashed_password="corrupted-hash", is_active=True, user_id="USR_TEST", role="viewer"
    )
    checked_hashes = []

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return account

    class FakeDB:
        def query(self, model):
            return Query()

    padding = []
    monkeypatch.setattr(auth, "verify_password",
                        lambda password, value: checked_hashes.append(value) or False)
    monkeypatch.setattr(auth, "burn_password_work", lambda password, iterations: padding.append(iterations))
    monkeypatch.setattr(auth, "write_audit", lambda *args, **kwargs: None)
    _bypass_human_challenge_for_direct_auth_unit_test(monkeypatch, auth)

    with pytest.raises(HTTPException) as exc:
        auth.login(UserLogin(email="broken@example.test", password="wrong-password"), None, FakeDB())

    assert exc.value.status_code == 401
    assert checked_hashes == ["corrupted-hash"]
    assert padding == [1_000_000]


def test_legacy_password_login_failure_is_padded_to_common_kdf_budget(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api.routes import auth
    from barekat_cell_therapy.schemas import UserLogin

    legacy_hash = "legacy-salt$" + "a" * 64
    account = SimpleNamespace(
        hashed_password=legacy_hash, is_active=True, user_id="USR_LEGACY", role="viewer"
    )
    checked_hashes = []
    padding = []

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return account

    class FakeDB:
        def query(self, model):
            return Query()

    monkeypatch.setattr(auth, "verify_password",
                        lambda password, value: checked_hashes.append(value) or False)
    monkeypatch.setattr(auth, "burn_password_work",
                        lambda password, iterations: padding.append(iterations))
    monkeypatch.setattr(auth, "write_audit", lambda *args, **kwargs: None)
    _bypass_human_challenge_for_direct_auth_unit_test(monkeypatch, auth)

    with pytest.raises(HTTPException) as exc:
        auth.login(UserLogin(email="legacy@example.test", password="wrong-password"), None, FakeDB())

    assert exc.value.status_code == 401
    assert checked_hashes == [legacy_hash]
    assert padding == [880_000]


def test_rate_limit_cannot_be_bypassed_by_changing_patient_ids():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.get("/api/v1/patients/{patient_id}")
    def get_patient(patient_id: str):
        return {"patient_id": patient_id}

    client = TestClient(app)
    for index in range(120):
        response = client.get(f"/api/v1/patients/PATIENT_{index}")
        assert response.status_code == 200
    assert client.get("/api/v1/patients/PATIENT_121").status_code == 429


def test_registration_endpoint_has_independent_auth_rate_limit():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.post("/api/v1/auth/register")
    def register():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(10):
        assert client.post("/api/v1/auth/register").status_code == 200
    assert client.post("/api/v1/auth/register").status_code == 429


def test_password_hash_well_formedness_bounds_and_digest_validation():
    from barekat_cell_therapy.core.security import (
        hash_password,
        password_hash_is_well_formed,
    )

    good = hash_password("password-for-format-test")
    assert password_hash_is_well_formed(good)
    assert not password_hash_is_well_formed("pbkdf2_sha256$9999999$salt$" + "a" * 64)
    assert not password_hash_is_well_formed("pbkdf2_sha256$600000$salt$" + "z" * 64)
    assert not password_hash_is_well_formed("corrupted")


def test_deployment_rejects_long_but_low_entropy_secrets():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        _valid_staging_settings(secret_key="0123456789abcdef" * 2)
    with pytest.raises(ValueError, match="SECRET_KEY"):
        _valid_staging_settings(secret_key="s" * 48)
    with pytest.raises(ValueError, match="BOOTSTRAP_ADMIN_TOKEN"):
        _valid_staging_settings(bootstrap_admin_token="b" * 48)
    with pytest.raises(ValueError, match="S3_ACCESS_KEY"):
        _valid_staging_settings(s3_secret_key="m" * 48)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        _valid_staging_settings(
            database_url="postgresql+psycopg2://cellforge:" + "p" * 48 + "@postgres/db"
        )
    with pytest.raises(ValueError, match="REDIS_URL"):
        _valid_staging_settings(redis_url="redis://:" + "r" * 48 + "@redis:6379/0")


def test_audit_read_redacts_legacy_details_and_records_audit_access():
    from types import SimpleNamespace
    from barekat_cell_therapy.api.routes.audit import list_audit

    legacy = SimpleNamespace(
        id=1,
        actor_id="USR_OLD",
        action="user.login",
        resource_type="user",
        resource_id="USR_OLD",
        detail_json='{"reason":"invalid_credentials","email":"old@example.test","password":"LEAKME","token":"LEAKME"}',
        created_at=None,
    )

    class Query:
        def order_by(self, *args, **kwargs):
            return self

        def limit(self, value):
            return self

        def all(self):
            return [legacy]

    class FakeDB:
        def __init__(self):
            self.added = []

        def query(self, model):
            return Query()

        def add(self, row):
            self.added.append(row)

        def commit(self):
            pass

    db = FakeDB()
    result = list_audit(50, db, SimpleNamespace(user_id="USR_ADMIN"))
    import json

    details = json.loads(result[0].detail_json)
    assert details == {"reason": "invalid_credentials"}
    assert "LEAKME" not in result[0].detail_json
    assert len(db.added) == 1
    assert db.added[0].action == "audit.read"
    assert db.added[0].actor_id == "USR_ADMIN"


def test_redis_rate_limit_is_shared_between_two_api_instances(monkeypatch):
    from barekat_cell_therapy.api import middleware

    rate_limit_secret = secrets.token_urlsafe(48)
    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            app_env="staging",
            secret_key=rate_limit_secret,
            api_prefix="/api/v1",
        ),
    )

    class SharedRedis:
        def __init__(self):
            self.counts = {}

        async def eval(self, script, key_count, key, window):
            self.counts[key] = self.counts.get(key, 0) + 1
            return [self.counts[key], window]

    shared_redis = SharedRedis()
    apps = []
    clients = []
    for _ in range(2):
        app = FastAPI()
        app.state.auth_rate_limit_redis = shared_redis
        app.add_middleware(middleware.AuthRateLimitMiddleware)

        @app.post("/api/v1/auth/login")
        def login():
            return {"ok": True}

        apps.append(app)
        clients.append(TestClient(app))

    for index in range(10):
        response = clients[index % 2].post("/api/v1/auth/login")
        assert response.status_code == 200
    assert clients[0].post("/api/v1/auth/login").status_code == 429
    assert len(shared_redis.counts) == 1


def test_client_cannot_evade_ip_limit_by_spoofing_forwarded_for():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.post("/api/v1/auth/login")
    def login():
        return {"ok": True}

    client = TestClient(app)
    for index in range(10):
        response = client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": f"198.51.100.{index + 1}"},
        )
        assert response.status_code == 200
    assert client.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "203.0.113.99"},
    ).status_code == 429


def test_validation_error_never_reflects_submitted_patient_identifier():
    from barekat_cell_therapy.api.main import create_app

    sentinel = "PHI-SECRET-CANARY-DO-NOT-REFLECT"
    response = TestClient(create_app()).post(
        "/api/v1/patients/",
        json={
            "patient_id": sentinel,
            "hla_profile": [],
            "antigen_expression": [
                {"antigen": "CD19", "expression_pct": 1000}
            ],
        },
    )
    assert response.status_code == 422
    assert sentinel not in response.text
    assert "input" not in response.json()["detail"][0]


def test_api_responses_are_not_cached_and_vary_by_authorization(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(api_prefix="/api/v1"),
    )
    app = FastAPI()
    app.add_middleware(middleware.SecurityHeadersMiddleware)

    @app.get("/api/v1/patient-profile")
    def patient_profile():
        return {"ok": True}

    response = TestClient(app).get("/api/v1/patient-profile")
    assert response.headers["Cache-Control"] == "no-store, private"
    assert response.headers["Pragma"] == "no-cache"
    assert "authorization" in response.headers["Vary"].lower()


def test_asgi_request_body_limit_rejects_content_length_over_limit():
    from barekat_cell_therapy.api.middleware import RequestBodyLimitMiddleware

    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware, max_body_bytes=32)

    @app.post("/api/v1/upload")
    def upload(payload: dict):
        return {"received": payload}

    response = TestClient(app).post(
        "/api/v1/upload",
        content=b"x" * 33,
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 413
    assert response.json() == {"detail": "Request body too large"}


def test_asgi_request_body_limit_rejects_oversized_streamed_body():
    import asyncio
    from barekat_cell_therapy.api.middleware import RequestBodyLimitMiddleware

    received = []
    sent = []
    messages = [
        {"type": "http.request", "body": b"a" * 20, "more_body": True},
        {"type": "http.request", "body": b"b" * 20, "more_body": False},
    ]

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    async def app(scope, inner_receive, inner_send):
        received.append(await inner_receive())
        await inner_send({"type": "http.response.start", "status": 200, "headers": []})
        await inner_send({"type": "http.response.body", "body": b"ok"})

    middleware_app = RequestBodyLimitMiddleware(app, max_body_bytes=32)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/upload",
        "headers": [],
    }
    asyncio.run(middleware_app(scope, receive, send))

    assert received == []
    assert sent[0]["status"] == 413
    assert sent[-1]["body"] == b'{"detail":"Request body too large"}'


def test_asgi_request_body_limit_replays_allowed_body_without_changes():
    import asyncio
    from barekat_cell_therapy.api.middleware import RequestBodyLimitMiddleware

    payload = b'{"patient_id":"PSEUDO_1"}'
    received = []
    sent = []

    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}

    async def send(message):
        sent.append(message)

    async def app(scope, inner_receive, inner_send):
        message = await inner_receive()
        received.append(message["body"])
        await inner_send({"type": "http.response.start", "status": 200, "headers": []})
        await inner_send({"type": "http.response.body", "body": b"ok"})

    middleware_app = RequestBodyLimitMiddleware(app, max_body_bytes=32)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/upload",
        "headers": [],
    }
    asyncio.run(middleware_app(scope, receive, send))

    assert received == [payload]
    assert sent[0]["status"] == 200


def test_trusted_proxy_chain_uses_first_untrusted_client_ip(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            secret_key=secrets.token_urlsafe(48),
            trusted_proxy_ips="10.0.0.0/8,192.0.2.10/32",
        ),
    )
    request = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.10"),
        headers={"x-forwarded-for": "203.0.113.8, 10.1.0.12"},
    )
    assert middleware.AuthRateLimitMiddleware._client_ip(request) == "203.0.113.8"


def test_forwarded_ip_is_ignored_when_direct_peer_is_not_trusted(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            secret_key=secrets.token_urlsafe(48),
            trusted_proxy_ips="10.0.0.0/8",
        ),
    )
    request = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.10"),
        headers={"x-forwarded-for": "203.0.113.8"},
    )
    assert middleware.AuthRateLimitMiddleware._client_ip(request) == "198.51.100.10"


def test_invalid_forwarded_ip_is_ignored_for_trusted_proxy(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api import middleware

    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            secret_key=secrets.token_urlsafe(48),
            trusted_proxy_ips="10.0.0.0/8",
        ),
    )
    request = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.10"),
        headers={"x-forwarded-for": "malformed-client-ip"},
    )
    assert middleware.AuthRateLimitMiddleware._client_ip(request) == "10.0.0.10"


def test_metrics_endpoint_has_independent_request_limit():
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.get("/metrics")
    def metrics():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(60):
        assert client.get("/metrics").status_code == 200
    limited = client.get("/metrics")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"

def test_ml_evaluation_route_has_a_dedicated_rate_limit(monkeypatch):
    from types import SimpleNamespace
    from barekat_cell_therapy.api import middleware
    from barekat_cell_therapy.api.middleware import AuthRateLimitMiddleware

    stable_secret = secrets.token_urlsafe(48)
    monkeypatch.setattr(
        middleware,
        "get_settings",
        lambda: SimpleNamespace(
            app_env="staging",
            api_prefix="/api/v1",
            secret_key=stable_secret,
            trusted_proxy_ips="",
        ),
    )

    class SharedRedis:
        def __init__(self):
            self.counts = {}

        async def eval(self, script, key_count, key, window):
            self.counts[key] = self.counts.get(key, 0) + 1
            return [self.counts[key], window]

    app = FastAPI()
    app.state.auth_rate_limit_redis = SharedRedis()
    app.add_middleware(AuthRateLimitMiddleware)

    @app.post("/api/v1/ml/evaluate")
    def evaluate():
        return {"ok": True}

    client = TestClient(app)
    for _ in range(3):
        assert client.post("/api/v1/ml/evaluate").status_code == 200
    limited = client.post("/api/v1/ml/evaluate")
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"


@pytest.mark.parametrize(
    "headers",
    [
        [(b"content-length", b"4"), (b"content-length", b"4")],
        [(b"content-length", b"4"), (b"transfer-encoding", b"chunked")],
        [(b"content-length", b"+4")],
    ],
)
def test_request_body_middleware_rejects_ambiguous_or_invalid_framing(headers):
    import asyncio
    from barekat_cell_therapy.api.middleware import RequestBodyLimitMiddleware

    sent = []
    app_called = []

    async def receive():
        return {"type": "http.request", "body": b"data", "more_body": False}

    async def send(message):
        sent.append(message)

    async def app(scope, inner_receive, inner_send):
        app_called.append(True)

    middleware_app = RequestBodyLimitMiddleware(app, max_body_bytes=32)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/upload",
        "headers": headers,
    }
    asyncio.run(middleware_app(scope, receive, send))

    assert app_called == []
    assert sent[0]["type"] == "http.response.start"
    assert sent[0]["status"] == 400
    assert sent[-1]["body"] == b'{"detail":"Invalid request framing"}' or sent[-1]["body"] == b'{"detail":"Invalid Content-Length"}'


def test_dashboard_security_headers_include_strict_content_security_policy():
    from barekat_cell_therapy.api.middleware import SecurityHeadersMiddleware

    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/dashboard/")
    def dashboard():
        return {"ok": True}

    response = TestClient(app).get("/dashboard/")
    policy = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "script-src 'self'" in policy
    assert "style-src 'self'" in policy
    assert "object-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "'unsafe-inline'" not in policy


def test_api_responses_do_not_receive_dashboard_specific_csp():
    from barekat_cell_therapy.api.middleware import SecurityHeadersMiddleware

    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/v1/health")
    def health():
        return {"ok": True}

    response = TestClient(app).get("/api/v1/health")
    assert "Content-Security-Policy" not in response.headers


def test_access_token_embeds_account_token_version(monkeypatch):
    from barekat_cell_therapy.core import security

    settings = Settings(secret_key="s" * 40)
    monkeypatch.setattr(security, "get_settings", lambda: settings)
    token = security.create_access_token("USR_1", "scientist", "researcher@example.test", 7)
    payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    assert payload["ver"] == 7


def test_rbac_rejects_revoked_token_version(monkeypatch):
    from barekat_cell_therapy.core import rbac

    database_user = SimpleNamespace(
        user_id="USR_1", is_active=True, role="scientist", token_version=3
    )

    class FakeQuery:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return database_user

    class FakeDB:
        def query(self, model):
            return FakeQuery()

    monkeypatch.setattr(
        rbac, "verify_access_token", lambda token: {"sub": "USR_1", "ver": 2}
    )
    with pytest.raises(HTTPException) as exc:
        rbac._resolve_active_user("previously-valid-token", FakeDB())
    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid or revoked token"


def test_rbac_accepts_current_token_version(monkeypatch):
    from barekat_cell_therapy.core import rbac

    database_user = SimpleNamespace(
        user_id="USR_1", is_active=True, role="scientist", token_version=3
    )

    class FakeQuery:
        def filter(self, *args, **kwargs):
            return self

        def first(self):
            return database_user

    class FakeDB:
        def query(self, model):
            return FakeQuery()

    monkeypatch.setattr(
        rbac, "verify_access_token", lambda token: {"sub": "USR_1", "ver": 3}
    )
    assert rbac._resolve_active_user("current-token", FakeDB()) is database_user


def test_logout_increments_token_version_and_audits(monkeypatch):
    from barekat_cell_therapy.api.routes import auth

    class FakeDB:
        def __init__(self):
            self.added = []
            self.commits = 0

        def add(self, value):
            self.added.append(value)

        def commit(self):
            self.commits += 1

    monkeypatch.setattr(auth, "write_audit", lambda *args, **kwargs: None)
    user = SimpleNamespace(user_id="USR_1", token_version=4)
    db = FakeDB()
    response = auth.logout(user, db)
    assert response.status_code == 204
    assert user.token_version == 5
    assert db.commits == 1
    assert db.added == [user]

def test_production_requires_workload_identity_and_compliance_worm_audit():
    values = _valid_production_settings_values()

    with pytest.raises(ValueError, match="S3_USE_IAM_ROLE"):
        Settings(**{**values, "s3_use_iam_role": False})

    with pytest.raises(ValueError, match="AUDIT_WORM_ENABLED"):
        Settings(**{**values, "audit_worm_enabled": False})

    with pytest.raises(ValueError, match="AUDIT_WORM_KMS_KEY_ID"):
        Settings(**{**values, "audit_worm_kms_key_id": ""})

    with pytest.raises(ValueError, match="AUDIT_WORM_HMAC_KEY"):
        Settings(**{**values, "audit_worm_hmac_key": "x" * 48})

    with pytest.raises(ValueError, match="AUDIT_WORM_RETENTION_DAYS"):
        Settings(**{**values, "audit_worm_retention_days": 30})


def test_production_rejects_static_aws_credential_environment_variables(monkeypatch):
    values = _valid_production_settings_values()
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "static-access-key-must-not-be-used")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "static-secret-key-must-not-be-used")

    with pytest.raises(ValueError, match="Static AWS credential environment variables"):
        Settings(**values)


def test_production_rejects_mismatched_worm_region_and_kms_key():
    values = _valid_production_settings_values()
    values["audit_worm_region"] = "us-east-1"
    with pytest.raises(ValueError, match="AUDIT_WORM_KMS_KEY_ID"):
        Settings(**values)

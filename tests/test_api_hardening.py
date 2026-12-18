"""API security, input-contract, error-handling and cross-resource regression tests."""

import base64
from datetime import datetime, timedelta, timezone
import json
import re
import secrets
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.config import Settings, get_settings
from barekat_cell_therapy.core.database import Base, SessionLocal, engine
from barekat_cell_therapy.core.security import (
    TokenDecodeError,
    create_access_token,
    hash_password,
    verify_access_token,
)
from barekat_cell_therapy.models import patient as _patient_models  # noqa: F401
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import SimulationResponse

P = "/api/v1"


def _human_challenge_headers(client):
    response = client.get(f"{P}/auth/challenge")
    assert response.status_code == 200
    challenge = response.json()
    operands = re.search(r"([0-9]{2})\s*\+\s*([0-9]{2})", challenge["question"])
    assert operands, challenge
    answer = str(int(operands.group(1)) + int(operands.group(2)))
    return {
        "X-Human-Challenge-ID": challenge["challenge_id"],
        "X-Human-Challenge-Answer": answer,
    }


@pytest.fixture(scope="module")
def api_client():
    Base.metadata.create_all(engine)
    with TestClient(create_app()) as client:
        yield client


def _patient_payload(patient_id: str) -> dict:
    return {
        "patient_id": patient_id,
        "hla_profile": [{"allele": "HLA-A*02:01", "copies": 1}],
        "antigen_expression": [{"antigen": "CD19", "expression_pct": 75.0}],
    }


def test_patient_endpoint_rejects_path_traversal_and_unknown_hla(api_client):
    traversal = api_client.post(f"{P}/patients/", json=_patient_payload("../outside"))
    assert traversal.status_code == 422
    assert "../outside" not in traversal.text
    assert api_client.post(
        f"{P}/patients/",
        json={
            "patient_id": f"CFP_{uuid.uuid4().hex}",
            "hla_profile": [{"allele": "HLA-B*07:02", "copies": 1}],
        },
    ).status_code == 422


def test_patient_endpoint_rejects_duplicate_features_and_unknown_fields(api_client):
    patient_id = f"CFP_{uuid.uuid4().hex}"
    duplicate = {
        "patient_id": patient_id,
        "antigen_expression": [
            {"antigen": "CD19", "expression_pct": 20},
            {"antigen": "CD19", "expression_pct": 80},
        ],
    }
    assert api_client.post(f"{P}/patients/", json=duplicate).status_code == 422

    invalid = _patient_payload(f"CFP_{uuid.uuid4().hex}")
    invalid["secret_note"] = "must-not-be-reflected"
    response = api_client.post(f"{P}/patients/", json=invalid)
    assert response.status_code == 422
    assert "must-not-be-reflected" not in response.text


def test_cross_patient_design_reuse_is_rejected(api_client):
    patient_a = f"CFP_{uuid.uuid4().hex}"
    patient_b = f"CFP_{uuid.uuid4().hex}"
    assert api_client.post(f"{P}/patients/", json=_patient_payload(patient_a)).status_code == 201
    assert api_client.post(f"{P}/patients/", json=_patient_payload(patient_b)).status_code == 201

    created = api_client.post(
        f"{P}/designs/",
        json={"patient_id": patient_a, "target_antigen": "CD19", "car_version": "CARv2"},
    )
    assert created.status_code == 201
    design_id = created.json()["design_id"]

    simulation = api_client.post(
        f"{P}/simulations/",
        json={"patient_id": patient_b, "design_id": design_id},
    )
    assert simulation.status_code == 409

    protocol = api_client.post(
        f"{P}/protocols/",
        json={"patient_id": patient_b, "design_id": design_id},
    )
    assert protocol.status_code == 409


def test_ml_evaluation_cannot_read_paths_outside_data_raw(api_client):
    response = api_client.post(
        f"{P}/ml/evaluate",
        params={"csv_path": "../../etc/passwd"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Dataset path must be inside data/raw"


def test_ml_evaluation_rejects_oversized_csv_before_parsing(api_client, monkeypatch, tmp_path):
    import barekat_cell_therapy.api.routes.ml as ml_routes

    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "oversized.csv").write_bytes(b"x" * (ml_routes.MAX_EVALUATION_CSV_BYTES + 1))
    monkeypatch.setattr(
        ml_routes,
        "evaluate_response_model",
        lambda frame: pytest.fail("oversized CSV must be rejected before evaluation"),
    )

    response = api_client.post(f"{P}/ml/evaluate", params={"csv_path": "oversized.csv"})
    assert response.status_code == 413
    assert response.json()["detail"] == "Dataset exceeds the 10 MiB evaluation limit"


def test_ml_evaluation_rejects_excessive_row_count(api_client, monkeypatch, tmp_path):
    import barekat_cell_therapy.api.routes.ml as ml_routes

    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "too-many-rows.csv").write_text(
        "value\n" + "1\n" * (ml_routes.MAX_EVALUATION_ROWS + 1),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        ml_routes,
        "evaluate_response_model",
        lambda frame: pytest.fail("oversized row count must be rejected before evaluation"),
    )

    response = api_client.post(f"{P}/ml/evaluate", params={"csv_path": "too-many-rows.csv"})
    assert response.status_code == 413
    assert response.json()["detail"] == "Dataset exceeds the 50000-row evaluation limit"


def test_ml_evaluation_maps_parser_errors_to_sanitized_client_error(
    api_client, monkeypatch, tmp_path
):
    import pandas as pd
    import barekat_cell_therapy.api.routes.ml as ml_routes

    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "invalid.csv").write_text("value\\n1\\n", encoding="utf-8")
    monkeypatch.setattr(
        ml_routes.pd,
        "read_csv",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            pd.errors.ParserError("sensitive parser diagnostic")
        ),
    )

    response = api_client.post(f"{P}/ml/evaluate", params={"csv_path": "invalid.csv"})
    assert response.status_code == 422
    assert response.json()["detail"] == "Dataset is not a readable CSV file"
    assert "sensitive parser diagnostic" not in response.text


def test_ml_evaluation_accepts_default_and_filename_paths_inside_data_raw(
    api_client, monkeypatch, tmp_path
):
    import pandas as pd

    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    pd.DataFrame({"value": [1, 2, 3]}).to_csv(raw_dir / "synthetic_patients.csv", index=False)
    pd.DataFrame({"value": [4, 5, 6]}).to_csv(raw_dir / "cohort.csv", index=False)
    expected_metrics = {
        "accuracy": 0.5,
        "sensitivity": {},
        "specificity": {},
        "precision": 0.5,
        "f1_score": 0.5,
        "roc_auc": 0.5,
        "confusion_matrix": {},
        "n_samples": 3,
    }
    monkeypatch.setattr(
        "barekat_cell_therapy.api.routes.ml.evaluate_response_model",
        lambda frame: expected_metrics,
    )

    default_response = api_client.post(f"{P}/ml/evaluate")
    filename_response = api_client.post(
        f"{P}/ml/evaluate",
        params={"csv_path": "cohort.csv"},
    )
    repository_relative_response = api_client.post(
        f"{P}/ml/evaluate",
        params={"csv_path": "data/raw/cohort.csv"},
    )

    assert default_response.status_code == 200
    assert filename_response.status_code == 200
    assert repository_relative_response.status_code == 200


def test_api_query_bounds_and_batch_identifier_uniqueness(api_client):
    assert api_client.get(f"{P}/audit/", params={"limit": 0}).status_code == 422
    assert api_client.get(f"{P}/audit/", params={"limit": 201}).status_code == 422
    duplicate_ids = ["CFP_11111111111111111111111111111111", "CFP_11111111111111111111111111111111"]
    assert api_client.post(
        f"{P}/simulations/batch",
        json={"patient_ids": duplicate_ids},
    ).status_code == 422


def test_invalid_bearer_tokens_are_rejected_not_downgraded(api_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    headers = {"Authorization": "Bearer not-a-valid-jwt"}
    assert api_client.get(f"{P}/ml/registry", headers=headers).status_code == 401
    assert api_client.post(
        f"{P}/auth/register",
        json={"email": f"bad-token-{uuid.uuid4().hex[:8]}@example.test", "password": "password-123"},
        headers=headers,
    ).status_code == 401


def test_inactive_accounts_cannot_login(api_client):
    email = f"inactive-{uuid.uuid4().hex[:8]}@example.test"
    with SessionLocal() as db:
        db.add(
            User(
                user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
                email=email,
                full_name="Inactive test account",
                hashed_password=hash_password("password-123"),
                role="scientist",
                is_active=False,
            )
        )
        db.commit()

    try:
        response = api_client.post(
            f"{P}/auth/login",
            json={"email": email, "password": "password-123"},
            headers=_human_challenge_headers(api_client),
        )
        assert response.status_code == 401
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.email == email).delete(synchronize_session=False)
            db.commit()


def test_staging_rejects_development_security_defaults():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(app_env="staging", auth_required=True)
    with pytest.raises(ValueError, match="AUTH_REQUIRED"):
        Settings(
            app_env="staging",
            secret_key=secrets.token_urlsafe(48),
            auth_required=False,
        )
    with pytest.raises(ValueError, match="BOOTSTRAP_ADMIN_TOKEN"):
        Settings(
            app_env="staging",
            secret_key=secrets.token_urlsafe(48),
            auth_required=True,
        )

    redis_password = secrets.token_urlsafe(40)
    valid = Settings(
        app_env="staging",
        secret_key=secrets.token_urlsafe(48),
        auth_required=True,
        bootstrap_admin_token=secrets.token_urlsafe(48),
        storage_backend="s3",
        s3_access_key="cellforge-test",
        s3_secret_key=secrets.token_urlsafe(48),
        database_url=(
            "postgresql+psycopg2://cellforge:"
            f"{secrets.token_urlsafe(40)}@postgres:5432/cellforge"
        ),
        redis_url=f"redis://:{redis_password}@redis:6379/0",
        celery_broker_url=f"redis://:{redis_password}@redis:6379/1",
        celery_result_backend=f"redis://:{redis_password}@redis:6379/2",
        phi_encryption_enabled=True,
        phi_encryption_active_key_id="test-1",
        phi_encryption_keys_json=json.dumps({
            "test-1": base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        }),
    )
    assert valid.app_env == "staging"

def test_disabled_registration_does_not_disclose_existing_emails(api_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "registration_enabled", False)
    email = f"existing-{uuid.uuid4().hex[:12]}@test.invalid"
    user_id = f"USR_{uuid.uuid4().hex[:10].upper()}"
    with SessionLocal() as db:
        db.add(
            User(
                user_id=user_id,
                email=email,
                full_name="Existing test account",
                hashed_password=hash_password("Strong-Test-Password-123"),
                role="viewer",
                is_active=True,
            )
        )
        db.commit()

    unknown_email = f"unknown-{uuid.uuid4().hex[:12]}@test.invalid"
    payload = {"password": "Strong-Test-Password-123", "role": "admin"}
    try:
        known = api_client.post(f"{P}/auth/register", json={"email": email, **payload})
        unknown = api_client.post(
            f"{P}/auth/register", json={"email": unknown_email, **payload}
        )
        assert known.status_code == unknown.status_code == 403
        assert known.json() == unknown.json()
        assert known.json() == {"detail": "Public registration is disabled"}
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.email.in_([email, unknown_email])).delete(
                synchronize_session=False
            )
            db.commit()


def test_explicit_development_registration_only_creates_viewers(api_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "registration_enabled", True)
    seed_email = f"seed-{uuid.uuid4().hex[:12]}@test.invalid"
    created_email = f"new-{uuid.uuid4().hex[:12]}@test.invalid"
    with SessionLocal() as db:
        db.add(
            User(
                user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
                email=seed_email,
                full_name="Seed account",
                hashed_password=hash_password("Strong-Test-Password-123"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()
    try:
        response = api_client.post(
            f"{P}/auth/register",
            json={
                "email": created_email,
                "password": "Strong-Test-Password-123",
                "role": "admin",
            },
            headers=_human_challenge_headers(api_client),
        )
        assert response.status_code == 201
        assert response.json()["role"] == "viewer"
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.email.in_([seed_email, created_email])).delete(
                synchronize_session=False
            )
            db.commit()


def test_staging_first_admin_requires_bootstrap_header(api_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "staging")
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "bootstrap_admin_token", "bootstrap-secret-1234567890-abcdefgh")

    class FakeRedis:
        def __init__(self):
            self.counts = {}

        async def eval(self, script, key_count, key, window):
            self.counts[key] = self.counts.get(key, 0) + 1
            return [self.counts[key], window]

    api_client.app.state.auth_rate_limit_redis = FakeRedis()
    email = f"bootstrap-{uuid.uuid4().hex[:8]}@example.test"
    payload = {"email": email, "password": "password-123", "role": "admin"}
    try:
        assert api_client.post(f"{P}/auth/register", json=payload).status_code == 403
        assert api_client.post(
            f"{P}/auth/register",
            json=payload,
            headers={"X-Bootstrap-Token": "wrong-token"},
        ).status_code == 403
        registered = api_client.post(
            f"{P}/auth/register",
            json=payload,
            headers={
                "X-Bootstrap-Token": "bootstrap-secret-1234567890-abcdefgh",
                **_human_challenge_headers(api_client),
            },
        )
        assert registered.status_code == 201
        assert registered.json()["role"] == "admin"
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.email == email).delete(synchronize_session=False)
            db.commit()


def test_jwt_requires_subject_and_expiration():
    token = jwt.encode(
        {"exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        get_settings().secret_key,
        algorithm="HS256",
    )
    with pytest.raises(TokenDecodeError):
        verify_access_token(token)


def test_simulation_response_contract_rejects_invalid_model_outputs():
    base = {
        "simulation_id": "SIM_TEST_001",
        "patient_id": "API_TEST_001",
        "design_id": "CAR_TEST_001",
        "status": "completed",
    }
    with pytest.raises(ValueError):
        SimulationResponse(**base, response_probability=1.01)
    with pytest.raises(ValueError):
        SimulationResponse(**base, neurotoxicity_risk=float("nan"))
    with pytest.raises(ValueError):
        SimulationResponse(**base, crs_grade=5)


def test_endpoint_authentication_matrix_for_public_and_restricted_routes(api_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_required", True)

    restricted = [
        ("GET", "/auth/me", None),
        ("POST", "/patients/", {"patient_id": f"CFP_{uuid.uuid4().hex}"}),
        ("GET", f"/patients/CFP_{uuid.uuid4().hex}", None),
        ("POST", "/designs/", {"patient_id": "CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}),
        ("GET", "/designs/NO_SUCH_DESIGN", None),
        ("POST", "/simulations/", {"patient_id": "CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "design_id": "AUTH_DESIGN"}),
        ("GET", "/simulations/NO_SUCH_SIMULATION", None),
        ("POST", "/protocols/", {"patient_id": "CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "design_id": "AUTH_DESIGN"}),
        ("POST", "/therapy/plan", {"patient_id": "CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}),
        ("POST", "/simulations/batch", {"patient_ids": ["CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]}),
        ("GET", "/jobs/NO_SUCH_JOB", None),
        ("GET", "/ml/registry", None),
        ("POST", "/ml/evaluate", None),
        ("GET", "/audit/", None),
    ]
    for method, path, payload in restricted:
        response = api_client.request(method, P + path, json=payload)
        assert response.status_code == 401, (method, path, response.status_code, response.text)

    # These endpoints are intentionally public and disclose no patient-specific data.
    assert api_client.get(f"{P}/health/live").status_code == 200
    governance = api_client.get(f"{P}/ml/governance")
    assert governance.status_code == 200
    assert governance.json()["clinical_use_allowed"] is False


def test_viewer_role_cannot_call_scientist_or_clinician_endpoints(api_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_required", True)
    email = f"viewer-matrix-{uuid.uuid4().hex[:8]}@example.test"
    user_id = f"USR_{uuid.uuid4().hex[:10].upper()}"
    with SessionLocal() as db:
        db.add(
            User(
                user_id=user_id,
                email=email,
                full_name="API matrix viewer",
                hashed_password=hash_password("password-123"),
                role="viewer",
                is_active=True,
            )
        )
        db.commit()

    # A forged elevated role claim must not override the database-backed viewer role.
    token = create_access_token(user_id, "admin", email)
    headers = {"Authorization": f"Bearer {token}"}
    try:
        cases = [
            ("POST", "/patients/", {"patient_id": f"CFP_{uuid.uuid4().hex}"}),
            ("POST", "/designs/", {"patient_id": "CFP_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}),
            ("GET", "/designs/NO_SUCH_DESIGN", None),
            ("POST", "/simulations/", {"patient_id": "CFP_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "design_id": "VIEWER_DESIGN"}),
            ("GET", "/simulations/NO_SUCH_SIMULATION", None),
            ("POST", "/protocols/", {"patient_id": "CFP_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "design_id": "VIEWER_DESIGN"}),
            ("POST", "/therapy/plan", {"patient_id": "CFP_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}),
            ("POST", "/simulations/batch", {"patient_ids": ["CFP_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"]}),
            ("GET", "/jobs/NO_SUCH_JOB", None),
            ("GET", "/ml/registry", None),
            ("POST", "/ml/evaluate", None),
            ("GET", "/audit/", None),
        ]
        for method, path, payload in cases:
            response = api_client.request(method, P + path, json=payload, headers=headers)
            assert response.status_code == 403, (
                method,
                path,
                response.status_code,
                response.text,
            )

        # Patient reads return HLA and antigen-expression data; viewers must not
        # learn whether a patient identifier exists or retrieve the profile.
        patient_profile = api_client.get(f"{P}/patients/CFP_cccccccccccccccccccccccccccccccc", headers=headers)
        # Per-patient ACL conceals missing/unassigned patient records with the same 404.
        assert patient_profile.status_code == 404
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.user_id == user_id).delete(synchronize_session=False)
            db.commit()


def test_unhandled_api_errors_do_not_leak_exception_details():
    app = create_app()

    @app.get("/__test/internal-error")
    def internal_error():
        raise RuntimeError("database password must never appear in the response")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/__test/internal-error")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "database password" not in response.text


def test_domain_not_found_errors_do_not_echo_patient_or_design_identifiers(api_client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_required", False)

    patient_secret = f"CFP_{uuid.uuid4().hex}"
    design_secret = f"PRIVATE_DESIGN_{uuid.uuid4().hex[:12]}"

    def fail_design(*args, **kwargs):
        raise ValueError(f"Patient not found: {patient_secret}")

    def fail_simulation(*args, **kwargs):
        raise ValueError(f"CAR design not found: {design_secret}")

    monkeypatch.setattr(
        "barekat_cell_therapy.api.routes.designs.therapy.create_car_design",
        fail_design,
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.api.routes.therapy.therapy.run_simulation",
        fail_simulation,
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.api.routes.therapy.therapy.create_protocol",
        fail_simulation,
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.api.routes.therapy.therapy.create_therapy_plan",
        fail_design,
    )

    responses = [
        api_client.post(
            f"{P}/designs/",
            json={"patient_id": patient_secret, "target_antigen": "CD19", "car_version": "CARv2"},
        ),
        api_client.post(
            f"{P}/simulations/",
            json={"patient_id": patient_secret, "design_id": design_secret},
        ),
        api_client.post(
            f"{P}/protocols/",
            json={"patient_id": patient_secret, "design_id": design_secret},
        ),
        api_client.post(
            f"{P}/therapy/plan",
            json={"patient_id": patient_secret, "car_version": "CARv2"},
        ),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404, 404]
    combined_body = " ".join(response.text for response in responses)
    assert patient_secret not in combined_body
    assert design_secret not in combined_body

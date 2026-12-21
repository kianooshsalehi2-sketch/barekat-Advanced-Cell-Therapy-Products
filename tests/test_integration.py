"""Integrated-system tests: API + DB + storage + trained model + RBAC + audit (hermetic)."""

import hashlib
import hmac
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.config import Settings, get_settings
from barekat_cell_therapy.core.database import Base, SessionLocal, engine
from barekat_cell_therapy.core.security import hash_password
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.predictor import load_response_model
from barekat_cell_therapy.ml.trainer import train_response_model
from barekat_cell_therapy.models import patient as _p  # noqa: F401
from barekat_cell_therapy.models import user as _u  # noqa: F401
from barekat_cell_therapy.models.user import User

P = "/api/v1"
TEST_PASSWORD = "cellforge-test-password"
REPO_REGISTRY = Path(__file__).resolve().parents[1] / "data" / "models" / "registry.json"


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(engine)
    df = generate_cell_therapy_data(300, seed=1)
    train_response_model(df, output_dir=get_settings().model_path)
    load_response_model.cache_clear()
    return TestClient(create_app())


def _patient(pid):
    return {
        "patient_id": pid,
        "hla_profile": [{"allele": "HLA-A*02:01", "copies": 1}],
        "antigen_expression": [
            {"antigen": "CD19", "expression_pct": 78.5},
            {"antigen": "HER2", "expression_pct": 12.0},
        ],
    }


def _seed_user(email: str, role: str) -> str:
    user_id = f"USR_{uuid.uuid4().hex[:10].upper()}"
    with SessionLocal() as db:
        db.add(
            User(
                user_id=user_id,
                email=email,
                full_name="CellForge Integration Test",
                hashed_password=hash_password(TEST_PASSWORD),
                role=role,
            )
        )
        db.commit()
    return user_id


def _login(client: TestClient, email: str, role: str) -> tuple[str, str]:
    user_id = _seed_user(email, role)
    response = client.post(
        f"{P}/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"], user_id


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_end_to_end_plan_uses_trained_model(client):
    token, _ = _login(client, "e2e-clinician@cellforge.test", "clinician")
    headers = _headers(token)
    assert client.post(f"{P}/patients/", json=_patient("E2E_1"), headers=headers).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "E2E_1"}, headers=headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["simulation"]["inference_source"] == "ml_model"
    assert body["simulation"]["explanation"]["method"] == "occlusion"
    assert 0 <= body["simulation"]["response_probability"] <= 1
    assert body["protocol"]["steps"]
    sim_id = body["simulation"]["simulation_id"]
    sim = client.get(f"{P}/simulations/{sim_id}", headers=headers)
    assert sim.status_code == 200
    assert sim.json()["simulation_id"] == sim_id


def test_training_never_touches_repo_registry():
    before = REPO_REGISTRY.read_bytes() if REPO_REGISTRY.exists() else None
    df = generate_cell_therapy_data(60, seed=2)
    train_response_model(df, output_dir=get_settings().model_path)
    after = REPO_REGISTRY.read_bytes() if REPO_REGISTRY.exists() else None
    assert before == after


def test_rbac_and_audit(client):
    # Anonymous users cannot access clinical resources or bootstrap an admin.
    assert client.post(f"{P}/patients/", json=_patient("RB_0")).status_code == 401
    denied = client.post(
        f"{P}/auth/register",
        json={"email": "anonymous-admin@cellforge.test", "password": TEST_PASSWORD, "role": "admin"},
    )
    assert denied.status_code == 403

    admin_token, admin_id = _login(client, "admin@cellforge.test", "admin")
    admin_headers = _headers(admin_token)

    evil = client.post(
        f"{P}/auth/register",
        json={"email": "evil@cellforge.test", "password": TEST_PASSWORD, "role": "admin"},
    )
    assert evil.status_code == 403

    for email, role in [
        ("viewer@cellforge.test", "viewer"),
        ("clinician@cellforge.test", "clinician"),
        ("clinician2@cellforge.test", "clinician"),
    ]:
        response = client.post(
            f"{P}/auth/register",
            json={"email": email, "password": TEST_PASSWORD, "role": role},
            headers=admin_headers,
        )
        assert response.status_code == 201, response.text

    viewer_login = client.post(
        f"{P}/auth/login",
        json={"email": "viewer@cellforge.test", "password": TEST_PASSWORD},
    )
    viewer_headers = _headers(viewer_login.json()["access_token"])

    clin_login = client.post(
        f"{P}/auth/login",
        json={"email": "clinician@cellforge.test", "password": TEST_PASSWORD},
    )
    clin_id = clin_login.json()["user_id"]
    clin_headers = _headers(clin_login.json()["access_token"])

    clin2_login = client.post(
        f"{P}/auth/login",
        json={"email": "clinician2@cellforge.test", "password": TEST_PASSWORD},
    )
    clin2_headers = _headers(clin2_login.json()["access_token"])

    # Clinician 1 owns RB_2 and RB_5; clinician 2 owns RB_4.
    assert client.post(f"{P}/patients/", json=_patient("RB_2"), headers=clin_headers).status_code == 201
    assert client.post(f"{P}/patients/", json=_patient("RB_5"), headers=clin_headers).status_code == 201
    assert client.post(f"{P}/patients/", json=_patient("RB_4"), headers=clin2_headers).status_code == 201
    assert client.post(f"{P}/patients/", json=_patient("RB_3"), headers=viewer_headers).status_code == 403

    # Resource-level ownership blocks BOLA/IDOR even for authenticated users.
    assert client.get(f"{P}/patients/RB_2", headers=viewer_headers).status_code == 404
    assert client.get(f"{P}/patients/RB_4", headers=clin_headers).status_code == 404
    assert client.get(f"{P}/patients/RB_2", headers=admin_headers).status_code == 200
    assert client.post(
        f"{P}/designs/",
        json={"patient_id": "RB_4", "target_antigen": "CD19"},
        headers=clin_headers,
    ).status_code == 404

    own_design = client.post(
        f"{P}/designs/",
        json={"patient_id": "RB_2", "target_antigen": "CD19"},
        headers=clin_headers,
    )
    assert own_design.status_code == 201, own_design.text
    design_id = own_design.json()["design_id"]

    # Patient/design association must be consistent even when both patients are owned by caller.
    assert client.post(
        f"{P}/simulations/",
        json={"patient_id": "RB_5", "design_id": design_id},
        headers=clin_headers,
    ).status_code == 404
    assert client.post(
        f"{P}/protocols/",
        json={"patient_id": "RB_5", "design_id": design_id},
        headers=clin_headers,
    ).status_code == 404

    other_plan = client.post(
        f"{P}/therapy/plan",
        json={"patient_id": "RB_4"},
        headers=clin2_headers,
    )
    assert other_plan.status_code == 201, other_plan.text
    other_design_id = other_plan.json()["design"]["design_id"]
    other_simulation_id = other_plan.json()["simulation"]["simulation_id"]
    assert client.get(f"{P}/designs/{other_design_id}", headers=clin_headers).status_code == 404
    assert client.get(
        f"{P}/simulations/{other_simulation_id}", headers=clin_headers
    ).status_code == 404
    assert client.get(
        f"{P}/simulations/{other_simulation_id}", headers=admin_headers
    ).status_code == 200

    assert client.get(f"{P}/audit/", headers=clin_headers).status_code == 403
    rows_response = client.get(f"{P}/audit/", headers=admin_headers)
    assert rows_response.status_code == 200
    rows = rows_response.json()
    actions = {row["action"] for row in rows}
    assert {"patient.create", "patient.read", "user.login", "user.register"} <= actions
    expected_audit_id = hmac.new(
        get_settings().audit_hmac_secret.encode("utf-8"),
        b"patient\\x00RB_2",
        hashlib.sha256,
    ).hexdigest()
    created = [
        row for row in rows
        if row["action"] == "patient.create" and row["resource_id"] == expected_audit_id
    ]
    assert created and created[0]["actor_id"] == clin_id
    assert all("RB_2" not in (row["detail_json"] or "") for row in rows)
    assert all(
        row["resource_id"] != "RB_2"
        for row in rows
        if row["resource_type"] == "patient" and row["resource_id"] is not None
    )
    assert admin_id != clin_id


def test_patient_identifiers_reject_path_traversal(client):
    token, _ = _login(client, "path-validation@cellforge.test", "clinician")
    response = client.post(
        f"{P}/patients/",
        json=_patient("../outside"),
        headers=_headers(token),
    )
    assert response.status_code == 422


def test_missing_antigens_do_not_crash(client):
    token, _ = _login(client, "sparse-clinician@cellforge.test", "clinician")
    headers = _headers(token)
    payload = {"patient_id": "SPARSE_1", "antigen_expression": [], "hla_profile": []}
    assert client.post(f"{P}/patients/", json=payload, headers=headers).status_code == 201
    r = client.post(
        f"{P}/therapy/plan",
        json={"patient_id": "SPARSE_1", "target_antigen": "CD19"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    assert json.dumps(r.json())


def test_deployment_refuses_insecure_security_defaults():
    assert Settings().auth_required is True
    assert Settings().allow_self_registration is False
    assert Settings().access_token_expire_minutes == 30

    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key="cellforge-development-secret-change-me")
    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key="x" * 40, auth_required=False)
    with pytest.raises(ValueError):
        Settings(app_env="staging", secret_key="x" * 40, auth_required=True, allow_self_registration=True)

    secure_deployment = {
        "secret_key": "x" * 40,
        "auth_required": True,
        "allow_self_registration": False,
        "phi_encryption_enabled": True,
        "phi_encryption_active_key_id": "test-v1",
        "phi_encryption_keys": '{"test-v1":"MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="}',
        "rate_limit_enabled": True,
        "storage_key_hmac_secret": "h" * 48,
        "audit_hmac_secret": "a" * 48,
        "database_url": "postgresql+psycopg2://cellforge:" + "d" * 48 + "@postgres/cellforge",
        "redis_url": "redis://:" + "r" * 48 + "@redis:6379/0",
        "s3_access_key": "cellforge-" + "a" * 16,
        "s3_secret_key": "s" * 48,
    }
    assert Settings(app_env="staging", **secure_deployment)

    production = {
        **secure_deployment,
        "phi_key_provider": "aws-kms",
        "phi_kms_key_id": "alias/cellforge-production",
        "phi_kms_region": "us-east-1",
        "phi_encryption_keys": "{}",
        "database_url": "postgresql+psycopg2://cellforge:" + "d" * 48 + "@db/cellforge?sslmode=verify-full",
        "redis_url": "rediss://:" + "r" * 48 + "@redis:6379/0",
        "celery_broker_url": "rediss://:" + "r" * 48 + "@redis:6379/1",
        "celery_result_backend": "rediss://:" + "r" * 48 + "@redis:6379/2",
        "s3_endpoint": "https://s3.example.invalid",
        "access_token_expire_minutes": 30,
    }
    assert Settings(app_env="production", **production)
    # Production can use AWS workload identity instead of static S3 access keys.
    iam_role_config = production | {"s3_access_key": "", "s3_secret_key": ""}
    assert Settings(app_env="production", **iam_role_config)



def test_production_rejects_example_credentials():
    common = {
        "secret_key": "x" * 48,
        "auth_required": True,
        "allow_self_registration": False,
        "phi_encryption_enabled": True,
        "rate_limit_enabled": True,
        "phi_key_provider": "aws-kms",
        "phi_kms_key_id": "alias/cellforge-production",
        "phi_kms_region": "us-east-1",
        "phi_encryption_keys": "{}",
        "storage_key_hmac_secret": "h" * 48,
        "database_url": "postgresql+psycopg2://cellforge:" + "d" * 48 + "@db/cellforge?sslmode=verify-full",
        "redis_url": "rediss://:" + "r" * 48 + "@redis:6379/0",
        "celery_broker_url": "rediss://:" + "r" * 48 + "@redis:6379/1",
        "celery_result_backend": "rediss://:" + "r" * 48 + "@redis:6379/2",
        "s3_endpoint": "https://s3.example.invalid",
        "s3_access_key": "cfci-" + "a" * 20,
        "s3_secret_key": "s" * 48,
    }
    invalid_configs = [
        {"database_url": "postgresql+psycopg2://cellforge:" + "development" + "x" * 32 + "@db/cellforge?sslmode=verify-full"},
        {"redis_url": "rediss://:" + "change-this" + "x" * 32 + "@redis:6379/0"},
        {"s3_access_key": "cellforge-local-access"},
        {"s3_access_key": "cfci-" + "a" * 20, "s3_secret_key": ""},
        {"s3_secret_key": "development" + "x" * 32},
        {"phi_key_provider": "local", "phi_kms_key_id": "", "phi_kms_region": ""},
        {"database_url": "postgresql+psycopg2://cellforge:" + "d" * 48 + "@db/cellforge"},
        {"redis_url": "redis://:" + "r" * 48 + "@redis:6379/0"},
        {"s3_endpoint": "http://s3.example.invalid"},
        {"phi_encryption_keys": '{"forbidden":"MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="}'},
    ]
    for override in invalid_configs:
        with pytest.raises(ValueError):
            Settings(app_env="production", **(common | override))



def test_dashboard_uses_strict_content_security_policy(client):
    response = client.get("/dashboard/")
    assert response.status_code == 200
    assert 'src="/dashboard/app.js"' in response.text
    assert "onclick=" not in response.text
    assert "unsafe-inline" not in response.headers["content-security-policy"]
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404

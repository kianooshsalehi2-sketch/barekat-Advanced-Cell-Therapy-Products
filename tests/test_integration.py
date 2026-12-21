"""Integrated-system tests: API + DB + storage + trained model + RBAC + audit (hermetic)."""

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
    # The API rejects anonymous users, and an empty users table never grants bootstrap admin.
    assert client.post(f"{P}/patients/", json=_patient("RB_0")).status_code == 401
    denied = client.post(
        f"{P}/auth/register",
        json={"email": "anonymous-admin@cellforge.test", "password": TEST_PASSWORD, "role": "admin"},
    )
    assert denied.status_code == 403

    admin_token, admin_id = _login(client, "admin@cellforge.test", "admin")
    admin_headers = _headers(admin_token)

    # Only an authenticated administrator may create accounts or assign roles.
    evil = client.post(
        f"{P}/auth/register",
        json={"email": "evil@cellforge.test", "password": TEST_PASSWORD, "role": "admin"},
    )
    assert evil.status_code == 403

    created_viewer = client.post(
        f"{P}/auth/register",
        json={"email": "viewer@cellforge.test", "password": TEST_PASSWORD, "role": "viewer"},
        headers=admin_headers,
    )
    assert created_viewer.status_code == 201, created_viewer.text
    assert created_viewer.json()["role"] == "viewer"
    viewer_login = client.post(
        f"{P}/auth/login",
        json={"email": "viewer@cellforge.test", "password": TEST_PASSWORD},
    )
    viewer_token = viewer_login.json()["access_token"]
    viewer_headers = _headers(viewer_token)

    created_clinician = client.post(
        f"{P}/auth/register",
        json={"email": "clinician@cellforge.test", "password": TEST_PASSWORD, "role": "clinician"},
        headers=admin_headers,
    )
    assert created_clinician.status_code == 201, created_clinician.text
    clin_login = client.post(
        f"{P}/auth/login",
        json={"email": "clinician@cellforge.test", "password": TEST_PASSWORD},
    )
    clin_token = clin_login.json()["access_token"]
    clin_id = clin_login.json()["user_id"]
    clin_headers = _headers(clin_token)

    assert client.post(f"{P}/patients/", json=_patient("RB_2"), headers=clin_headers).status_code == 201
    assert client.post(f"{P}/patients/", json=_patient("RB_3"), headers=viewer_headers).status_code == 403
    assert client.get(f"{P}/patients/RB_2", headers=viewer_headers).status_code == 200
    assert client.get(f"{P}/audit/", headers=clin_headers).status_code == 403
    rows_response = client.get(f"{P}/audit/", headers=admin_headers)
    assert rows_response.status_code == 200
    rows = rows_response.json()
    actions = {row["action"] for row in rows}
    assert {"patient.create", "patient.read", "user.login", "user.register"} <= actions
    created = [row for row in rows if row["action"] == "patient.create" and row["resource_id"] == "RB_2"]
    assert created and created[0]["actor_id"] == clin_id
    assert admin_id != clin_id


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

    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key="cellforge-development-secret-change-me")
    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key="x" * 40, auth_required=False)
    with pytest.raises(ValueError):
        Settings(app_env="staging", secret_key="x" * 40, auth_required=True, allow_self_registration=True)

    assert Settings(app_env="staging", secret_key="x" * 40, auth_required=True)
    assert Settings(app_env="production", secret_key="x" * 40, auth_required=True)

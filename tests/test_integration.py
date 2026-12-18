"""Integrated-system tests: API + DB + storage + trained model + RBAC + audit (hermetic)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.config import Settings, get_settings
from barekat_cell_therapy.core.database import Base, engine
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.predictor import load_response_model
from barekat_cell_therapy.ml.trainer import train_response_model
from barekat_cell_therapy.models import patient as _p  # noqa: F401
from barekat_cell_therapy.models import user as _u  # noqa: F401

P = "/api/v1"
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


def test_end_to_end_plan_uses_trained_model(client):
    assert client.post(f"{P}/patients/", json=_patient("E2E_1")).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "E2E_1"})
    assert r.status_code == 201
    body = r.json()
    assert body["simulation"]["inference_source"] == "ml_model"
    assert body["simulation"]["explanation"]["method"] == "occlusion"
    assert 0 <= body["simulation"]["response_probability"] <= 1
    assert body["protocol"]["steps"]
    sim_id = body["simulation"]["simulation_id"]
    assert client.get(f"{P}/simulations/{sim_id}").json()["simulation_id"] == sim_id


def test_training_never_touches_repo_registry():
    before = REPO_REGISTRY.read_bytes() if REPO_REGISTRY.exists() else None
    df = generate_cell_therapy_data(60, seed=2)
    train_response_model(df, output_dir=get_settings().model_path)
    after = REPO_REGISTRY.read_bytes() if REPO_REGISTRY.exists() else None
    assert before == after


def test_rbac_and_audit(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_required", True)
    bootstrap_secret = "unit-test-bootstrap-token-0123456789"
    monkeypatch.setattr(get_settings(), "bootstrap_admin_token", bootstrap_secret)
    assert client.post(f"{P}/patients/", json=_patient("RB_0")).status_code == 401

    def login(email, role, admin_tok=None, bootstrap=False):
        headers = {}
        if admin_tok:
            headers["Authorization"] = f"Bearer {admin_tok}"
        if bootstrap:
            headers["X-Bootstrap-Token"] = bootstrap_secret
        created = client.post(
            f"{P}/auth/register",
            json={"email": email, "password": "pw-123456", "role": role},
            headers=headers or None,
        )
        assert created.status_code == 201, created.text
        return client.post(
            f"{P}/auth/login", json={"email": email, "password": "pw-123456"}
        ).json()

    first = login("first@t.test", "admin", bootstrap=True)
    admin_tok = first["access_token"]

    # Unauthenticated registration cannot self-assign a role or create an account.
    blocked = client.post(
        f"{P}/auth/register",
        json={"email": "evil@t.test", "password": "pw-123456", "role": "admin"},
    )
    assert blocked.status_code == 403

    evil = login("evil@t.test", "viewer", admin_tok)
    viewer = {"Authorization": f"Bearer {evil['access_token']}"}
    assert client.post(f"{P}/patients/", json=_patient("RB_1"), headers=viewer).status_code == 403

    clin = login("c@t.test", "clinician", admin_tok)
    hc = {"Authorization": f"Bearer {clin['access_token']}"}
    assert client.post(f"{P}/patients/", json=_patient("RB_2"), headers=hc).status_code == 201
    assert client.get(f"{P}/patients/RB_2", headers=viewer).status_code == 403
    assert client.get(f"{P}/patients/RB_2", headers=hc).status_code == 200
    assert client.get(f"{P}/audit/", headers=hc).status_code == 403
    rows = client.get(f"{P}/audit/", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    actions = {r["action"] for r in rows}
    assert {"patient.create", "patient.read", "user.login"} <= actions
    created = [r for r in rows if r["action"] == "patient.create" and r["resource_id"] == "RB_2"]
    assert created and created[0]["actor_id"] == clin["user_id"]


def test_missing_antigens_do_not_crash(client):
    payload = {"patient_id": "SPARSE_1", "antigen_expression": [], "hla_profile": []}
    assert client.post(f"{P}/patients/", json=payload).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "SPARSE_1", "target_antigen": "CD19"})
    assert r.status_code == 201
    assert json.dumps(r.json())  # serialisable, finite


def test_production_refuses_dev_security_defaults():
    with pytest.raises(ValueError):
        Settings(app_env="production")
    with pytest.raises(ValueError):
        Settings(app_env="production", secret_key="x" * 40, auth_required=False)
    with pytest.raises(ValueError, match="PHI encryption"):
        Settings(app_env="production", secret_key="x" * 40, auth_required=True)


def test_security_sensitive_api_surfaces_are_closed(client, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "auth_required", False)
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/metrics").status_code == 401

    outside_csv = tmp_path / "outside_dataset.csv"
    outside_csv.write_text("Treatment_Response\\n0\\n1\\n", encoding="utf-8")
    response = client.post(
        f"{P}/ml/evaluate", params={"csv_path": str(outside_csv)}
    )
    assert response.status_code == 400

    bad_patient = client.post(
        f"{P}/patients/",
        json={"patient_id": "../../outside", "hla_profile": [], "antigen_expression": []},
    )
    assert bad_patient.status_code == 422


def test_login_rejects_deactivated_accounts(client):
    """Inactive accounts cannot obtain fresh tokens or reuse an old token."""
    from uuid import uuid4

    from sqlalchemy.orm import Session

    from barekat_cell_therapy.core.security import hash_password
    from barekat_cell_therapy.models.user import User

    email = f"inactive-{uuid4().hex[:10]}@test.invalid"
    password = "Strong-Test-Password-123"
    user_id = f"USR_{uuid4().hex[:10].upper()}"
    with Session(engine) as db:
        db.add(
            User(
                user_id=user_id,
                email=email,
                full_name="Inactive test account",
                hashed_password=hash_password(password),
                role="viewer",
                is_active=True,
            )
        )
        db.commit()

    login = client.post(f"{P}/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    token = login.json()["access_token"]

    with Session(engine) as db:
        user = db.query(User).filter(User.user_id == user_id).one()
        user.is_active = False
        db.commit()

    assert client.post(f"{P}/auth/login", json={"email": email, "password": password}).status_code == 401
    assert client.get(
        f"{P}/auth/me", headers={"Authorization": f"Bearer {token}"}
    ).status_code == 401


def test_disabled_registration_does_not_disclose_existing_emails(client, monkeypatch):
    """Closed registration returns the same denial for known and unknown emails."""
    from uuid import uuid4

    from sqlalchemy.orm import Session

    from barekat_cell_therapy.core.security import hash_password
    from barekat_cell_therapy.models.user import User

    settings = get_settings()
    monkeypatch.setattr(settings, "registration_enabled", False)
    email = f"known-{uuid4().hex[:10]}@test.invalid"
    with Session(engine) as db:
        db.add(
            User(
                user_id=f"USR_{uuid4().hex[:10].upper()}",
                email=email,
                full_name="Existing test account",
                hashed_password=hash_password("Strong-Test-Password-123"),
                role="viewer",
                is_active=True,
            )
        )
        db.commit()

    payload = {"password": "Strong-Test-Password-123", "role": "viewer"}
    known = client.post(f"{P}/auth/register", json={"email": email, **payload})
    unknown = client.post(
        f"{P}/auth/register",
        json={"email": f"unknown-{uuid4().hex[:10]}@test.invalid", **payload},
    )
    assert known.status_code == unknown.status_code == 403

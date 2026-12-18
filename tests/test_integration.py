"""Integrated-system tests: API + DB + storage + trained model + RBAC + audit (hermetic)."""

import hashlib
import hmac
import json
import re
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.config import Settings, get_settings
from barekat_cell_therapy.core.database import Base, SessionLocal, engine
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


def _human_challenge_headers(client):
    challenge_response = client.get(f"{P}/auth/challenge")
    assert challenge_response.status_code == 200
    challenge = challenge_response.json()
    operands = re.search(r"([0-9]{2})\s*\+\s*([0-9]{2})", challenge["question"])
    assert operands, challenge
    answer = str(int(operands.group(1)) + int(operands.group(2)))
    return {
        "X-Human-Challenge-ID": challenge["challenge_id"],
        "X-Human-Challenge-Answer": answer,
    }


def _patient(pid):
    return {
        "patient_id": pid,
        "hla_profile": [
            {"allele": "HLA-A*02:01", "copies": 1},
            {"allele": "HLA-DRB1*01:01", "copies": 1},
        ],
        "antigen_expression": [
            {"antigen": "HER2", "expression_pct": 12.0},
            {"antigen": "EGFR", "expression_pct": 18.0},
            {"antigen": "PD-L1", "expression_pct": 8.0},
            {"antigen": "CD19", "expression_pct": 78.5},
            {"antigen": "CD20", "expression_pct": 15.0},
            {"antigen": "BCMA", "expression_pct": 4.0},
            {"antigen": "MUC1", "expression_pct": 21.0},
            {"antigen": "CEA", "expression_pct": 6.0},
        ],
    }


def test_end_to_end_plan_uses_trained_model(client):
    assert client.post(f"{P}/patients/", json=_patient("CFP_00000000000000000000000000000001")).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "CFP_00000000000000000000000000000001"})
    assert r.status_code == 201
    body = r.json()
    assert body["simulation"]["inference_source"] == "ml_model_research_only"
    assert body["simulation"]["research_only"] is True
    assert body["simulation"]["clinical_use_allowed"] is False
    assert body["simulation"]["treatment_decision_support_allowed"] is False
    assert body["simulation"]["clinical_narrative"] is None
    assert body["design"]["research_only"] is True
    assert body["design"]["clinical_use_allowed"] is False
    assert body["design"]["treatment_decision_support_allowed"] is False
    assert body["protocol"]["research_only"] is True
    assert body["protocol"]["clinical_use_allowed"] is False
    assert body["protocol"]["treatment_decision_support_allowed"] is False
    assert body["research_only"] is True
    assert body["clinical_use_allowed"] is False
    assert body["treatment_decision_support_allowed"] is False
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
    from uuid import uuid4

    from barekat_cell_therapy.core.security import hash_password
    from barekat_cell_therapy.models.user import User

    settings = get_settings()
    monkeypatch.setattr(settings, "auth_required", True)
    monkeypatch.setattr(settings, "registration_enabled", False)
    assert client.post(f"{P}/patients/", json=_patient("CFP_00000000000000000000000000000002")).status_code == 401

    admin_email = f"admin-{uuid4().hex[:12]}@test.invalid"
    admin_password = "pw-123456"
    with SessionLocal() as db:
        db.add(
            User(
                user_id=f"USR_{uuid4().hex[:10].upper()}",
                email=admin_email,
                full_name="RBAC test administrator",
                hashed_password=hash_password(admin_password),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    first = client.post(
        f"{P}/auth/login",
        json={"email": admin_email, "password": admin_password},
        headers=_human_challenge_headers(client),
    ).json()
    admin_tok = first["access_token"]

    # Public registration is disabled; admin-mediated creation remains available.
    public_attempt = client.post(
        f"{P}/auth/register",
        json={"email": "evil-public@t.test", "password": "pw-123456", "role": "admin"},
    )
    assert public_attempt.status_code == 403

    def login(email, role, admin_token):
        response = client.post(
            f"{P}/auth/register",
            json={"email": email, "password": "pw-123456", "role": role},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert response.status_code in {201, 409}
        return client.post(
            f"{P}/auth/login",
            json={"email": email, "password": "pw-123456"},
            headers=_human_challenge_headers(client),
        ).json()

    evil = login(f"evil-{uuid4().hex[:8]}@t.test", "viewer", admin_tok)
    assert evil["role"] == "viewer"
    viewer = {"Authorization": f"Bearer {evil['access_token']}"}
    assert client.post(f"{P}/patients/", json=_patient("CFP_00000000000000000000000000000003"), headers=viewer).status_code == 403

    clin = login("c@t.test", "clinician", admin_tok)
    hc = {"Authorization": f"Bearer {clin['access_token']}"}
    assert client.post(f"{P}/patients/", json=_patient("CFP_00000000000000000000000000000004"), headers=hc).status_code == 201
    # A patient manage grant cannot bypass the target account's API role.
    viewer_manage_grant = client.post(
        f"{P}/patients/CFP_00000000000000000000000000000004/access",
        json={"user_id": evil["user_id"], "permission": "manage"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert viewer_manage_grant.status_code == 422
    assert client.post(f"{P}/designs/", json={"patient_id": "CFP_00000000000000000000000000000004"}, headers=hc).status_code == 403
    # Clinicians cannot access the unvalidated model-dependent workflow.
    assert client.post(f"{P}/therapy/plan", json={"patient_id": "CFP_00000000000000000000000000000004"}, headers=hc).status_code == 403
    scientist = login("s@t.test", "scientist", admin_tok)
    scientist_token = scientist["access_token"]
    hs = {"Authorization": f"Bearer {scientist_token}"}

    # The account directory is visible to an authenticated administrator only
    # and never includes password material.
    directory = client.get(
        f"{P}/auth/users", headers={"Authorization": f"Bearer {admin_tok}"}
    )
    assert directory.status_code == 200
    directory_users = directory.json()
    assert {row["user_id"] for row in directory_users} >= {
        first["user_id"], evil["user_id"], clin["user_id"], scientist["user_id"],
    }
    assert all("hashed_password" not in row and "password" not in row for row in directory_users)
    assert client.get(f"{P}/auth/users", headers=hs).status_code == 403
    assert client.get(f"{P}/auth/users", headers=viewer).status_code == 403
    assert client.get(f"{P}/auth/users").status_code == 401
    granted = client.post(
        f"{P}/patients/CFP_00000000000000000000000000000004/access",
        json={"user_id": scientist["user_id"], "permission": "manage"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert granted.status_code == 201
    research_plan = client.post(f"{P}/therapy/plan", json={"patient_id": "CFP_00000000000000000000000000000004"}, headers=hs)
    assert research_plan.status_code == 201
    plan_body = research_plan.json()
    assert plan_body["simulation"]["clinical_use_allowed"] is False
    design_id = plan_body["design"]["design_id"]
    simulation_id = plan_body["simulation"]["simulation_id"]
    assert client.get(f"{P}/designs/{design_id}", headers=hc).status_code == 403
    assert client.get(f"{P}/simulations/{simulation_id}", headers=hc).status_code == 403
    assert client.get(f"{P}/simulations/{simulation_id}", headers=hs).status_code == 200
    assert client.get(f"{P}/jobs/NO_SUCH_JOB", headers=hc).status_code == 403
    assert client.get(f"{P}/ml/registry", headers=hc).status_code == 403
    assert client.get(f"{P}/ml/registry", headers=hs).status_code == 200
    # Viewer accounts cannot read sensitive profile fields without an explicit grant.
    assert client.get(f"{P}/patients/CFP_00000000000000000000000000000004", headers=viewer).status_code == 404
    viewer_read_grant = client.post(
        f"{P}/patients/CFP_00000000000000000000000000000004/access",
        json={"user_id": evil["user_id"], "permission": "read"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert viewer_read_grant.status_code == 201
    assert client.get(
        f"{P}/patients/CFP_00000000000000000000000000000004", headers=viewer
    ).status_code == 200
    # A read grant never promotes a viewer to clinician or scientist.
    assert client.post(
        f"{P}/patients/", json=_patient("CFP_00000000000000000000000000000006"), headers=viewer
    ).status_code == 403
    assert client.post(
        f"{P}/therapy/plan",
        json={"patient_id": "CFP_00000000000000000000000000000004"},
        headers=viewer,
    ).status_code == 403
    # Clinicians retain traceable read access to research patient profiles.
    assert client.get(f"{P}/patients/CFP_00000000000000000000000000000004", headers=hc).status_code == 200
    assert client.get(f"{P}/audit/", headers=hs).status_code == 403
    assert client.get(f"{P}/audit/", headers=hc).status_code == 403
    rows = client.get(f"{P}/audit/", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    actions = {r["action"] for r in rows}
    assert {"patient.create", "patient.read", "user.login"} <= actions
    audit_key = get_settings().secret_key.encode("utf-8")
    audit_message = (
        b"cellforge:audit:patient:v1:"
        + "CFP_00000000000000000000000000000004".encode("utf-8")
    )
    hashed_patient_ref = hmac.new(
        audit_key, audit_message, hashlib.sha256
    ).hexdigest()
    created = [
        r for r in rows
        if r["action"] == "patient.create" and r["resource_id"] == hashed_patient_ref
    ]
    assert created and created[0]["actor_id"] == clin["user_id"]


def test_missing_antigens_do_not_crash(client):
    payload = {"patient_id": "CFP_00000000000000000000000000000005", "antigen_expression": [], "hla_profile": []}
    assert client.post(f"{P}/patients/", json=payload).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "CFP_00000000000000000000000000000005", "target_antigen": "CD19"})
    assert r.status_code == 201
    assert json.dumps(r.json())  # serialisable, finite


def test_public_model_governance_endpoint_discloses_research_only_status(client):
    response = client.get(f"{P}/ml/governance")
    assert response.status_code == 200
    body = response.json()
    assert body["model_version"] == "v2"
    assert body["model_status"] == "research_only"
    assert body["production_version"] is None
    assert body["clinical_use_allowed"] is False
    assert body["treatment_decision_support_allowed"] is False
    assert body["release_blocked"] is True


def test_production_refuses_dev_security_defaults():
    with pytest.raises(ValueError):
        Settings(app_env="production")
    with pytest.raises(ValueError):
        Settings(
            app_env="production",
            secret_key=secrets.token_urlsafe(48),
            auth_required=False,
        )

    redis_password = secrets.token_urlsafe(40)
    valid = Settings(
        app_env="production",
        secret_key=secrets.token_urlsafe(48),
        auth_required=True,
        bootstrap_admin_token=secrets.token_urlsafe(48),
        storage_backend="s3",
        s3_use_iam_role=True,
        s3_access_key="",
        s3_secret_key="",
        s3_endpoint="https://s3.cellforge.test",
        audit_worm_enabled=True,
        audit_worm_bucket="cellforge-audit-worm",
        audit_worm_region="eu-central-1",
        audit_worm_kms_key_id="arn:aws:kms:eu-central-1:123456789012:key/87654321-4321-4321-4321-ba0987654321",
        audit_worm_hmac_key=secrets.token_urlsafe(48),
        audit_worm_retention_days=3650,
        database_url=(
            "postgresql+psycopg2://cellforge:"
            f"{secrets.token_urlsafe(40)}@postgres:5432/cellforge?sslmode=verify-full"
        ),
        redis_url=f"rediss://:{redis_password}@redis:6379/0",
        celery_broker_url=f"rediss://:{redis_password}@redis:6379/1",
        celery_result_backend=f"rediss://:{redis_password}@redis:6379/2",
        phi_encryption_enabled=True,
        phi_encryption_provider="aws_kms",
        phi_encryption_active_key_id="",
        phi_encryption_keys_json="",
        phi_encryption_legacy_keys_json="",
        phi_encryption_migration_complete=True,
        phi_kms_key_id="arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab",
        phi_kms_region="eu-central-1",
    )
    assert valid.app_env == "production"

def test_production_startup_blocks_unvalidated_v2(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "app_env", "production")
    with pytest.raises(RuntimeError, match="Production startup blocked"):
        with TestClient(create_app()):
            pass



def test_legacy_simulation_record_never_reexposes_clinical_narrative(client):
    from barekat_cell_therapy.models.patient import Simulation

    row = Simulation(
        simulation_id="LEGACY_SIM_001",
        patient_id="LEGACY_PATIENT_001",
        design_id="LEGACY_DESIGN_001",
        status="completed",
        response_probability=0.82,
        predicted_response=True,
        crs_grade=2,
        neurotoxicity_risk=0.05,
        efficacy_score=0.7,
        safety_score=0.6,
        longitudinal_json="[]",
        explanation_json=json.dumps({
            "model_version": "v1",
            "predicted_outcome": "responder",
            "confidence": 0.82,
            "top_features": [],
            "method": "feature_importance",
            "clinical_narrative": "Legacy clinical recommendation must not be shown",
            "inference_source": "ml_model",
            "clinical_use_allowed": True,
            "treatment_decision_support_allowed": True,
        }),
    )
    with SessionLocal() as db:
        db.add(row)
        db.commit()

    response = client.get(f"{P}/simulations/LEGACY_SIM_001")
    assert response.status_code == 200
    payload = response.json()
    assert payload["clinical_narrative"] is None
    assert payload["inference_source"] == "ml_model_research_only"
    assert payload["research_only"] is True
    assert payload["clinical_use_allowed"] is False
    assert payload["treatment_decision_support_allowed"] is False
    assert payload["validation_status"] == "not_established"

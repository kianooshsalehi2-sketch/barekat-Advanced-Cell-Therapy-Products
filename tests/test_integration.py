"""Integrated-system tests: API + DB + storage + trained model + RBAC + audit (hermetic)."""

import base64
import json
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
    assert client.post(f"{P}/patients/", json=_patient("E2E_1")).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "E2E_1"})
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
    monkeypatch.setattr(get_settings(), "auth_required", True)
    assert client.post(f"{P}/patients/", json=_patient("RB_0")).status_code == 401

    def login(email, role, admin_tok=None):
        h = {"Authorization": f"Bearer {admin_tok}"} if admin_tok else None
        client.post(
            f"{P}/auth/register",
            json={"email": email, "password": "pw-123456", "role": role},
            headers=h,
        )
        return client.post(f"{P}/auth/login", json={"email": email, "password": "pw-123456"}).json()

    first = login("first@t.test", "admin")  # bootstrap; may already exist from earlier runs
    admin_tok = first["access_token"]
    # self-registration can never grant a privileged role
    evil = login("evil@t.test", "admin")
    assert evil["role"] == "viewer"
    viewer = {"Authorization": f"Bearer {evil['access_token']}"}
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "staging")

    class FakeRedis:
        def __init__(self):
            self.counts = {}

        async def eval(self, script, key_count, key, window):
            key = str(key)
            self.counts[key] = self.counts.get(key, 0) + 1
            return [self.counts[key], window]

    client.app.state.auth_rate_limit_redis = FakeRedis()
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    assert client.post(
        f"{P}/auth/register",
        json={"email": "public-stage@t.test", "password": "pw-123456", "role": "viewer"},
    ).status_code == 403
    assert client.post(
        f"{P}/auth/register",
        json={"email": "viewer-stage@t.test", "password": "pw-123456", "role": "viewer"},
        headers=viewer,
    ).status_code == 403
    invited = client.post(
        f"{P}/auth/register",
        json={"email": "admin-invited@t.test", "password": "pw-123456", "role": "clinician"},
        headers=admin_headers,
    )
    assert invited.status_code == 201
    assert invited.json()["role"] == "clinician"
    monkeypatch.setattr(settings, "app_env", "development")
    client.app.state.auth_rate_limit_redis = None
    assert client.post(f"{P}/patients/", json=_patient("RB_1"), headers=viewer).status_code == 403

    clin = login("c@t.test", "clinician", admin_tok)
    hc = {"Authorization": f"Bearer {clin['access_token']}"}
    assert client.post(f"{P}/patients/", json=_patient("RB_2"), headers=hc).status_code == 201
    other_clinician = login("other-c@t.test", "clinician", admin_tok)
    other_clinician_headers = {"Authorization": f"Bearer {other_clinician['access_token']}"}
    assert client.post(
        f"{P}/patients/", json=_patient("RB_2"), headers=other_clinician_headers
    ).status_code == 404
    assert client.post(
        f"{P}/patients/", json=_patient("RB_2"), headers=hc
    ).status_code == 409
    assert client.post(f"{P}/designs/", json={"patient_id": "RB_2"}, headers=hc).status_code == 403
    # Clinicians cannot access the unvalidated model-dependent workflow.
    assert client.post(f"{P}/therapy/plan", json={"patient_id": "RB_2"}, headers=hc).status_code == 403
    scientist = login("s@t.test", "scientist", admin_tok)
    scientist_token = scientist["access_token"]
    hs = {"Authorization": f"Bearer {scientist_token}"}
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    assert client.post(
        f"{P}/patients/RB_2/access",
        json={"user_id": scientist["user_id"], "permission": "manage"},
        headers=admin_headers,
    ).status_code == 201
    assert client.post(
        f"{P}/patients/RB_2/access",
        json={"user_id": evil["user_id"], "permission": "read"},
        headers=admin_headers,
    ).status_code == 201
    research_plan = client.post(f"{P}/therapy/plan", json={"patient_id": "RB_2"}, headers=hs)
    assert research_plan.status_code == 201
    plan_body = research_plan.json()
    assert plan_body["simulation"]["clinical_use_allowed"] is False
    design_id = plan_body["design"]["design_id"]
    simulation_id = plan_body["simulation"]["simulation_id"]
    assert client.get(f"{P}/designs/{design_id}", headers=hc).status_code == 403
    assert client.get(f"{P}/simulations/{simulation_id}", headers=hc).status_code == 403
    assert client.get(f"{P}/designs/{design_id}", headers=hs).status_code == 200
    assert client.get(f"{P}/simulations/{simulation_id}", headers=hs).status_code == 200
    assert client.get(f"{P}/jobs/NO_SUCH_JOB", headers=hc).status_code == 403
    assert client.get(f"{P}/ml/registry", headers=hc).status_code == 403
    assert client.get(f"{P}/ml/registry", headers=hs).status_code == 200
    assert client.get(f"{P}/patients/RB_2", headers=viewer).status_code == 200
    assert client.delete(
        f"{P}/patients/RB_2/access/{evil['user_id']}", headers=admin_headers
    ).status_code == 204
    assert client.get(f"{P}/patients/RB_2", headers=viewer).status_code == 404
    assert client.get(f"{P}/audit/", headers=hs).status_code == 403
    assert client.get(f"{P}/audit/", headers=hc).status_code == 403
    rows = client.get(f"{P}/audit/", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    actions = {r["action"] for r in rows}
    assert {"patient.create", "patient.read", "design.read", "simulation.read", "user.login"} <= actions
    created = [r for r in rows if r["action"] == "patient.create" and r["resource_id"] == "RB_2"]
    assert created and created[0]["actor_id"] == clin["user_id"]


def test_missing_antigens_do_not_crash(client):
    payload = {"patient_id": "SPARSE_1", "antigen_expression": [], "hla_profile": []}
    assert client.post(f"{P}/patients/", json=payload).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "SPARSE_1", "target_antigen": "CD19"})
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
        s3_access_key="cellforge-test",
        s3_secret_key=secrets.token_urlsafe(48),
        database_url=(
            "postgresql+psycopg2://cellforge_app:"
            f"{secrets.token_urlsafe(40)}@db.example.test:5432/cellforge?sslmode=verify-full"
        ),
        app_database_role="cellforge_app",
        migration_database_url=(
            "postgresql+psycopg2://cellforge_migrator:"
            f"{secrets.token_urlsafe(40)}@db.example.test:5432/cellforge?sslmode=verify-full"
        ),
        redis_url=f"rediss://:{redis_password}@redis.example.test:6380/0",
        celery_broker_url=f"rediss://:{redis_password}@redis.example.test:6380/1",
        celery_result_backend=f"rediss://:{redis_password}@redis.example.test:6380/2",
        s3_endpoint="https://s3.example.test",
        phi_encryption_enabled=True,
        phi_encryption_key_provider="aws_kms",
        phi_encryption_kms_key_id="alias/cellforge-test",
        aws_region="eu-central-1",
        phi_encryption_active_key_id="test-1",
        phi_encryption_keys_json=json.dumps({
            "test-1": base64.b64encode(secrets.token_bytes(64)).decode("ascii")
        }),
    )
    assert valid.app_env == "production"

def test_production_startup_blocks_unvalidated_v2(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "phi_encryption_enabled", True)
    monkeypatch.setattr(settings, "phi_encryption_key_provider", "env")
    monkeypatch.setattr(settings, "phi_encryption_active_key_id", "test-1")
    monkeypatch.setattr(
        settings,
        "phi_encryption_keys_json",
        json.dumps({"test-1": base64.b64encode(bytes(range(32))).decode("ascii")}),
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.ml.predictor.load_response_model",
        lambda: {"metrics": {"model_version": "v2"}},
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.api.main.model_governance",
        lambda registry, version=None: {"clinical_use_allowed": False},
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.core.database.validate_production_database_role",
        lambda: None,
    )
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

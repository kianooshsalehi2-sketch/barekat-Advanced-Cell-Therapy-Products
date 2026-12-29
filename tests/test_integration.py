"""Integrated-system tests: API + DB + storage + trained model + public dashboard + audit (hermetic)."""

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


def test_dashboard_api_is_public_and_authentication_routes_are_removed(client):
    assert client.get(f"{P}/ml/registry").status_code == 200
    assert client.get(f"{P}/audit/").status_code == 200
    assert client.post(f"{P}/auth/login", json={}).status_code == 404
    assert client.post(f"{P}/auth/register", json={}).status_code == 404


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
        )

    redis_password = secrets.token_urlsafe(40)
    valid = Settings(
        app_env="production",
        secret_key=secrets.token_urlsafe(48),
        storage_backend="s3",
        s3_access_key="cellforge-test",
        s3_secret_key=secrets.token_urlsafe(48),
        s3_endpoint="https://s3.cellforge.test",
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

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
    train_response_model(
        df,
        output_dir=get_settings().model_path,
        training_data_provenance={
            "source_classification": "synthetic_generated_test_fixture",
            "generation_source": "generate_cell_therapy_data",
            "seed": 1,
            "clinical_use": False,
        },
    )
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
    assert body["simulation"]["clinical_use"] is False
    assert body["simulation"]["response_evidence_status"] == "internal_holdout_only"
    assert body["simulation"]["response_training_data_provenance"]["source_classification"] == (
        "synthetic_generated_test_fixture"
    )
    assert body["simulation"]["toxicity_evidence_status"] == "heuristic_simulation_only"
    assert "Research simulation only" in body["simulation"]["use_restriction"]
    assert body["protocol"]["steps"]
    assert body["protocol"]["clinical_use"] is False
    assert body["protocol"]["manufacturing_release_authorized"] is False
    assert body["protocol"]["protocol_evidence_status"] == "illustrative_template_not_GMP_validated"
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
        h = (
            {"Authorization": f"Bearer {admin_tok}"}
            if admin_tok
            else {"X-Bootstrap-Token": "test-only-bootstrap-token"}
        )
        client.post(
            f"{P}/auth/register",
            json={"email": email, "password": "pw-1234567890", "role": role},
            headers=h,
        )
        return client.post(f"{P}/auth/login", json={"email": email, "password": "pw-1234567890"}).json()

    first = login("first@t.test", "admin")  # bootstrap; may already exist from earlier runs
    admin_tok = first["access_token"]
    # self-registration can never grant a privileged role
    evil = login("evil@t.test", "admin")
    assert evil["role"] == "viewer"
    viewer = {"Authorization": f"Bearer {evil['access_token']}"}
    assert client.post(f"{P}/patients/", json=_patient("RB_1"), headers=viewer).status_code == 403

    clin = login("c@t.test", "clinician", admin_tok)
    hc = {"Authorization": f"Bearer {clin['access_token']}"}
    workspace = client.post(
        f"{P}/workspaces", json={"name": "RBAC workspace"}, headers=hc
    )
    assert workspace.status_code == 201, workspace.text
    project = client.post(
        f"{P}/projects",
        json={"workspace_id": workspace.json()["workspace_id"], "name": "RBAC project"},
        headers=hc,
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["project_id"]

    patient_payload = _patient("RB_2") | {"project_id": project_id}
    created_patient = client.post(f"{P}/patients/", json=patient_payload, headers=hc)
    assert created_patient.status_code == 201, created_patient.text
    assert client.get(
        f"{P}/patients/RB_2", params={"project_id": project_id}, headers=hc
    ).status_code == 200
    # Role permission alone does not bypass project ownership.
    assert client.get(
        f"{P}/patients/RB_2", params={"project_id": project_id}, headers=viewer
    ).status_code == 404
    assert client.get(f"{P}/audit/", headers=hc).status_code == 403
    assert client.get(f"{P}/auth/users", headers=viewer).status_code == 403
    user_directory = client.get(
        f"{P}/auth/users", headers={"Authorization": f"Bearer {admin_tok}"}
    )
    assert user_directory.status_code == 200
    assert all("hashed_password" not in row for row in user_directory.json())
    rows = client.get(f"{P}/audit/", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    actions = {r["action"] for r in rows}
    assert {"patient.create", "patient.read", "user.login"} <= actions
    from barekat_cell_therapy.core.phi import blind_index
    created = [
        r for r in rows
        if r["action"] == "patient.create"
        and r["resource_id"] == blind_index("RB_2", "audit_logs.resource_id")
    ]
    assert created and created[0]["actor_id"] == clin["user_id"]


def test_missing_antigens_do_not_crash(client):
    payload = {"patient_id": "SPARSE_1", "antigen_expression": [], "hla_profile": []}
    assert client.post(f"{P}/patients/", json=payload).status_code == 201
    r = client.post(f"{P}/therapy/plan", json={"patient_id": "SPARSE_1", "target_antigen": "CD19"})
    assert r.status_code == 201
    assert json.dumps(r.json())  # serialisable, finite


def test_production_refuses_development_security_defaults(monkeypatch):
    import barekat_cell_therapy.core.config as config_module

    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(app_env="production")
    with pytest.raises(ValueError, match="AUTH_REQUIRED"):
        Settings(app_env="production", secret_key="x" * 40, auth_required=False)

    base_secure = {
        "app_env": "production",
        "secret_key": "x" * 40,
        "auth_required": True,
        "debug": False,
        "audit_log_enabled": True,
        "storage_backend": "s3",
        "s3_endpoint": "https://objects.example.invalid",
        "s3_access_key": "cellforge-production",
        "s3_secret_key": "y" * 40,
        "phi_encryption_enabled": True,
    }
    with pytest.raises(ValueError, match="REDIS_URL"):
        Settings(**base_secure)

    secure = base_secure | {
        "redis_url": "rediss://redis.example.invalid:6380/0",
        "celery_broker_url": "rediss://redis.example.invalid:6380/1",
        "celery_result_backend": "rediss://redis.example.invalid:6380/2",
    }
    with pytest.raises(ValueError, match="PHI_SECRETS_MANAGER_SECRET_ID"):
        Settings(**secure)
    with pytest.raises(ValueError, match="S3_SSE_KMS_KEY_ID"):
        Settings(**(secure | {
            "phi_secrets_manager_secret_id":
                "arn:aws:secretsmanager:eu-central-1:123456789012:secret:cellforge-test"
        }))

    secure = secure | {
        "phi_secrets_manager_secret_id":
            "arn:aws:secretsmanager:eu-central-1:123456789012:secret:cellforge-test",
        "s3_sse_kms_key_id":
            "arn:aws:kms:eu-central-1:123456789012:key/test-key",
    }
    monkeypatch.setattr(config_module, "PHI_ENCRYPTION_IMPLEMENTED", False)
    with pytest.raises(ValueError, match="PHI encryption"):
        Settings(**secure)
    with pytest.raises(ValueError, match="PHI encryption"):
        Settings(**(secure | {"app_env": "staging"}))

    monkeypatch.setattr(config_module, "PHI_ENCRYPTION_IMPLEMENTED", True)
    assert Settings(**secure)
    secure_staging = secure | {"app_env": "staging"}
    assert Settings(**secure_staging)

    for secure_environment in (secure, secure_staging):
        for override, expected_error in (
            ({"debug": True}, "DEBUG"),
            ({"auth_required": False}, "AUTH_REQUIRED"),
            ({"audit_log_enabled": False}, "AUDIT_LOG_ENABLED"),
            ({"storage_backend": "local"}, "STORAGE_BACKEND"),
            ({"s3_endpoint": "http://objects.example.invalid"}, "HTTPS"),
            ({"s3_access_key": "barekat"}, "S3 credentials"),
            ({"s3_secret_key": "barekatsecret"}, "S3 credentials"),
            ({"redis_url": "redis://redis.example.invalid:6379/0"}, "REDIS_URL"),
            ({"celery_broker_url": "redis://redis.example.invalid:6379/1"}, "Celery"),
            ({"phi_encryption_enabled": False}, "PHI encryption"),
            ({"phi_secrets_manager_secret_id": None}, "PHI_SECRETS_MANAGER_SECRET_ID"),
            ({"s3_sse_kms_key_id": None}, "S3_SSE_KMS_KEY_ID"),
            ({"phi_keyring_json": '{"keys":{}}'}, "PHI_KEYRING_JSON"),
        ):
            with pytest.raises(ValueError, match=expected_error):
                Settings(**(secure_environment | override))

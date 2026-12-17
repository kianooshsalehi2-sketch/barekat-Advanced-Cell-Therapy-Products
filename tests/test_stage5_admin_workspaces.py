"""Stage 5 administrator lifecycle and workspace access-control tests."""

import hashlib

import pytest
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.database import Base, SessionLocal, engine
from barekat_cell_therapy.models.patient import CarDesign, Patient, Simulation, ProductionProtocol, BatchJob
from barekat_cell_therapy.models.project import Project
from barekat_cell_therapy.models.user import AuditLog, User
from barekat_cell_therapy.core.security import needs_rehash, verify_password
from barekat_cell_therapy.core.phi import blind_index
from barekat_cell_therapy.models.workspace import Workspace


@pytest.fixture
def client():
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        db.query(BatchJob).delete()
        db.query(ProductionProtocol).delete()
        db.query(Simulation).delete()
        db.query(CarDesign).delete()
        db.query(Patient).delete()
        db.query(Project).delete()
        db.query(Workspace).delete()
        db.query(AuditLog).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()
    with TestClient(create_app()) as test_client:
        yield test_client
    db = SessionLocal()
    try:
        db.query(BatchJob).delete()
        db.query(ProductionProtocol).delete()
        db.query(Simulation).delete()
        db.query(CarDesign).delete()
        db.query(Patient).delete()
        db.query(AuditLog).delete()
        db.query(Project).delete()
        db.query(Workspace).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()


def _register_admin(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        headers={"X-Bootstrap-Token": "test-only-bootstrap-token"},
        json={
            "email": "root@cellforge.test",
            "password": "initial-root-password",
            "full_name": "Root Administrator",
            "role": "admin",
        },
    )
    assert response.status_code == 201, response.text
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "root@cellforge.test", "password": "initial-root-password"},
    )
    assert login.status_code == 200, login.text
    return login.json()


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create_user(client: TestClient, admin_token: str, email: str, role: str) -> dict:
    response = client.post(
        "/api/v1/auth/users",
        headers=_headers(admin_token),
        json={
            "email": email,
            "full_name": email.split("@")[0],
            "password": "strong-initial-password",
            "role": role,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client: TestClient, email: str, password: str = "strong-initial-password") -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_admin_can_create_users_and_duplicate_email_is_rejected(client):
    admin = _register_admin(client)
    created = _create_user(client, admin["access_token"], "scientist@cellforge.test", "scientist")
    assert created["role"] == "scientist"
    assert created["is_active"] is True

    duplicate = client.post(
        "/api/v1/auth/users",
        headers=_headers(admin["access_token"]),
        json={
            "email": "scientist@cellforge.test",
            "password": "strong-initial-password",
            "role": "viewer",
        },
    )
    assert duplicate.status_code == 409

    directory = client.get("/api/v1/auth/users", headers=_headers(admin["access_token"]))
    assert directory.status_code == 200
    assert any(row["user_id"] == created["user_id"] for row in directory.json())
    assert all("hashed_password" not in row for row in directory.json())


def test_non_admin_cannot_create_or_manage_users(client):
    admin = _register_admin(client)
    viewer = _create_user(client, admin["access_token"], "viewer@cellforge.test", "viewer")
    headers = _headers(_login(client, viewer["email"])["access_token"])

    denied_create = client.post(
        "/api/v1/auth/users",
        headers=headers,
        json={
            "email": "intruder@cellforge.test",
            "password": "strong-initial-password",
            "role": "admin",
        },
    )
    assert denied_create.status_code == 403
    denied_list = client.get("/api/v1/auth/users", headers=headers)
    assert denied_list.status_code == 403


def test_deactivation_revokes_existing_token_and_blocks_login(client):
    admin = _register_admin(client)
    created = _create_user(client, admin["access_token"], "worker@cellforge.test", "clinician")
    user_login = _login(client, created["email"])

    disabled = client.patch(
        f"/api/v1/auth/users/{created['user_id']}/status",
        headers=_headers(admin["access_token"]),
        json={"is_active": False},
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    stale_token = client.get("/api/v1/auth/me", headers=_headers(user_login["access_token"]))
    assert stale_token.status_code == 401
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": created["email"], "password": "strong-initial-password"},
    )
    assert new_login.status_code == 401

    reenabled = client.patch(
        f"/api/v1/auth/users/{created['user_id']}/status",
        headers=_headers(admin["access_token"]),
        json={"is_active": True},
    )
    assert reenabled.status_code == 200
    assert reenabled.json()["is_active"] is True
    assert _login(client, created["email"])["access_token"]


def test_admin_role_changes_and_last_admin_guard(client):
    admin = _register_admin(client)
    last_admin = client.patch(
        f"/api/v1/auth/users/{admin['user_id']}/status",
        headers=_headers(admin["access_token"]),
        json={"is_active": False},
    )
    assert last_admin.status_code == 409

    self_demote = client.patch(
        f"/api/v1/auth/users/{admin['user_id']}/role",
        headers=_headers(admin["access_token"]),
        json={"role": "viewer"},
    )
    assert self_demote.status_code == 409

    second_admin = _create_user(client, admin["access_token"], "second-admin@cellforge.test", "admin")
    second_token = _login(client, second_admin["email"])["access_token"]
    demoted = client.patch(
        f"/api/v1/auth/users/{second_admin['user_id']}/role",
        headers=_headers(admin["access_token"]),
        json={"role": "scientist"},
    )
    assert demoted.status_code == 200
    assert demoted.json()["role"] == "scientist"

    changed = client.patch(
        f"/api/v1/auth/users/{second_admin['user_id']}/role",
        headers=_headers(admin["access_token"]),
        json={"role": "admin"},
    )
    assert changed.status_code == 200
    disabled_first = client.patch(
        f"/api/v1/auth/users/{admin['user_id']}/status",
        headers=_headers(second_token),
        json={"is_active": False},
    )
    assert disabled_first.status_code == 200
    assert disabled_first.json()["is_active"] is False


def test_user_administration_events_are_audited(client):
    admin = _register_admin(client)
    created = _create_user(client, admin["access_token"], "audited@cellforge.test", "viewer")
    client.patch(
        f"/api/v1/auth/users/{created['user_id']}/role",
        headers=_headers(admin["access_token"]),
        json={"role": "clinician"},
    )
    client.patch(
        f"/api/v1/auth/users/{created['user_id']}/status",
        headers=_headers(admin["access_token"]),
        json={"is_active": False},
    )
    events = client.get("/api/v1/audit/?limit=100", headers=_headers(admin["access_token"]))
    assert events.status_code == 200
    actions = {item["action"] for item in events.json()}
    assert {"user.admin_create", "user.admin_role_change", "user.admin_status_change"} <= actions


def test_workspaces_are_owner_scoped_and_soft_archived(client):
    admin = _register_admin(client)
    clinician = _create_user(client, admin["access_token"], "owner@cellforge.test", "clinician")
    other = _create_user(client, admin["access_token"], "other@cellforge.test", "clinician")
    owner_token = _login(client, clinician["email"])["access_token"]
    other_token = _login(client, other["email"])["access_token"]

    created = client.post(
        "/api/v1/workspaces",
        headers=_headers(owner_token),
        json={"name": "CAR-T response project", "description": "Research metadata only"},
    )
    assert created.status_code == 201, created.text
    workspace = created.json()
    assert workspace["owner_user_id"] == clinician["user_id"]

    duplicate = client.post(
        "/api/v1/workspaces",
        headers=_headers(owner_token),
        json={"name": "CAR-T response project", "description": ""},
    )
    assert duplicate.status_code == 409

    hidden = client.get(
        f"/api/v1/workspaces/{workspace['workspace_id']}",
        headers=_headers(other_token),
    )
    assert hidden.status_code == 404

    update = client.patch(
        f"/api/v1/workspaces/{workspace['workspace_id']}",
        headers=_headers(owner_token),
        json={"description": "Updated research note"},
    )
    assert update.status_code == 200
    assert update.json()["description"] == "Updated research note"

    archived = client.delete(
        f"/api/v1/workspaces/{workspace['workspace_id']}",
        headers=_headers(owner_token),
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"

    active_list = client.get("/api/v1/workspaces", headers=_headers(owner_token))
    assert active_list.status_code == 200
    assert active_list.json() == []
    all_list = client.get(
        "/api/v1/workspaces?include_archived=true",
        headers=_headers(owner_token),
    )
    assert all_list.status_code == 200
    assert len(all_list.json()) == 1


def test_workspace_routes_require_identity_and_role(client):
    admin = _register_admin(client)
    viewer = _create_user(client, admin["access_token"], "readonly@cellforge.test", "viewer")
    viewer_token = _login(client, viewer["email"])["access_token"]

    unauthenticated = client.get("/api/v1/workspaces")
    assert unauthenticated.status_code == 401

    cannot_create = client.post(
        "/api/v1/workspaces",
        headers=_headers(viewer_token),
        json={"name": "No write access", "description": ""},
    )
    assert cannot_create.status_code == 403

    can_list = client.get("/api/v1/workspaces", headers=_headers(viewer_token))
    assert can_list.status_code == 200


def test_dashboard_includes_user_and_workspace_management_controls():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    for marker in (
        'id="createUserForm"',
        'id="newUserPassword"',
        'id="userList"',
        '"/auth/users/"',
        'id="createWorkspaceForm"',
        'id="workspaceList"',
        '"/workspaces"',
    ):
        assert marker in html



def test_projects_bind_therapy_records_and_reject_cross_project_access(client):
    admin = _register_admin(client)
    owner = _create_user(client, admin["access_token"], "project-owner@cellforge.test", "scientist")
    outsider = _create_user(client, admin["access_token"], "project-outsider@cellforge.test", "scientist")
    owner_token = _login(client, owner["email"])["access_token"]
    outsider_token = _login(client, outsider["email"])["access_token"]

    workspace_response = client.post(
        "/api/v1/workspaces",
        headers=_headers(owner_token),
        json={"name": "Project isolation workspace", "description": "test"},
    )
    assert workspace_response.status_code == 201, workspace_response.text
    workspace_id = workspace_response.json()["workspace_id"]

    project_response = client.post(
        "/api/v1/projects",
        headers=_headers(owner_token),
        json={"workspace_id": workspace_id, "name": "Project Alpha"},
    )
    assert project_response.status_code == 201, project_response.text
    project_id = project_response.json()["project_id"]

    second_project = client.post(
        "/api/v1/projects",
        headers=_headers(owner_token),
        json={"workspace_id": workspace_id, "name": "Project Beta"},
    )
    assert second_project.status_code == 201, second_project.text
    second_project_id = second_project.json()["project_id"]

    created_patient = client.post(
        "/api/v1/patients/",
        headers=_headers(owner_token),
        json={
            "project_id": project_id,
            "patient_id": "SYNTH_PROJECT_ALPHA_001",
            "hla_profile": [{"allele": "HLA-A*02:01", "copies": 1}],
            "antigen_expression": [{"antigen": "CD19", "expression_pct": 80}],
        },
    )
    assert created_patient.status_code == 201, created_patient.text
    assert created_patient.json()["project_id"] == project_id

    same_owner_wrong_project = client.get(
        "/api/v1/patients/SYNTH_PROJECT_ALPHA_001",
        params={"project_id": second_project_id},
        headers=_headers(owner_token),
    )
    assert same_owner_wrong_project.status_code == 404

    foreign_owner = client.get(
        f"/api/v1/patients/SYNTH_PROJECT_ALPHA_001?project_id={project_id}",
        headers=_headers(outsider_token),
    )
    assert foreign_owner.status_code == 404

    foreign_project_write = client.post(
        "/api/v1/patients/",
        headers=_headers(outsider_token),
        json={"project_id": project_id, "patient_id": "CROSS_TENANT_001"},
    )
    assert foreign_project_write.status_code == 404

    created_design = client.post(
        "/api/v1/designs/",
        headers=_headers(owner_token),
        json={
            "project_id": project_id,
            "patient_id": "SYNTH_PROJECT_ALPHA_001",
            "target_antigen": "CD19",
            "car_version": "CARv3",
        },
    )
    assert created_design.status_code == 201, created_design.text
    design_id = created_design.json()["design_id"]

    design_wrong_project = client.get(
        f"/api/v1/designs/{design_id}?project_id={second_project_id}",
        headers=_headers(owner_token),
    )
    assert design_wrong_project.status_code == 404

    design_foreign_owner = client.get(
        f"/api/v1/designs/{design_id}?project_id={project_id}",
        headers=_headers(outsider_token),
    )
    assert design_foreign_owner.status_code == 404
    design_owner = client.get(
        f"/api/v1/designs/{design_id}?project_id={project_id}",
        headers=_headers(owner_token),
    )
    assert design_owner.status_code == 200

    # Every scoped artifact row records the same project as its parent patient/design.
    db = SessionLocal()
    try:
        patient = db.query(Patient).filter(
            Patient.patient_id_hash == blind_index(
                "SYNTH_PROJECT_ALPHA_001", "patients.patient_id"
            )
        ).one()
        design = db.query(CarDesign).filter(CarDesign.design_id == design_id).one()
        assert patient.project_id == project_id
        assert design.project_id == project_id
        assert design.patient_id == patient.patient_id
        assert patient.profile_object_key.startswith(f"projects/{project_id}/")
        assert design.design_object_key.startswith(f"projects/{project_id}/")
        db.add(Simulation(
            simulation_id="SIM_PROJECT_ALPHA_001",
            project_id=project_id,
            patient_id=patient.patient_id,
            patient_id_hash=blind_index(patient.patient_id, "simulations.patient_id"),
            design_id=design.design_id,
            status="pending",
        ))
        db.add(BatchJob(
            job_id="JOB_PROJECT_ALPHA_001",
            project_id=project_id,
            job_type="simulate",
            status="pending",
            total_items=1,
            completed_items=0,
        ))
        db.commit()
    finally:
        db.close()

    simulation_wrong_project = client.get(
        "/api/v1/simulations/SIM_PROJECT_ALPHA_001",
        params={"project_id": second_project_id},
        headers=_headers(owner_token),
    )
    assert simulation_wrong_project.status_code == 404
    simulation_owner = client.get(
        f"/api/v1/simulations/SIM_PROJECT_ALPHA_001?project_id={project_id}",
        headers=_headers(owner_token),
    )
    assert simulation_owner.status_code == 200

    job_wrong_project = client.get(
        "/api/v1/jobs/JOB_PROJECT_ALPHA_001",
        params={"project_id": second_project_id},
        headers=_headers(owner_token),
    )
    assert job_wrong_project.status_code == 404
    job_owner = client.get(
        f"/api/v1/jobs/JOB_PROJECT_ALPHA_001?project_id={project_id}",
        headers=_headers(owner_token),
    )
    assert job_owner.status_code == 200

    own_audit = client.get(
        "/api/v1/audit/",
        params={"project_id": project_id},
        headers=_headers(owner_token),
    )
    assert own_audit.status_code == 200, own_audit.text
    audit_actions = {item["action"] for item in own_audit.json()}
    assert {"patient.create", "design.read", "simulation.read", "batch_job.read"} <= audit_actions
    foreign_audit = client.get(
        "/api/v1/audit/",
        params={"project_id": project_id},
        headers=_headers(outsider_token),
    )
    assert foreign_audit.status_code == 404

    # Archived projects are readable for record review but cannot accept new writes.
    archived = client.delete(
        f"/api/v1/projects/{project_id}",
        headers=_headers(owner_token),
    )
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    read_archived = client.get(
        f"/api/v1/patients/SYNTH_PROJECT_ALPHA_001?project_id={project_id}",
        headers=_headers(owner_token),
    )
    assert read_archived.status_code == 200
    denied_archived_write = client.post(
        "/api/v1/patients/",
        headers=_headers(owner_token),
        json={"project_id": project_id, "patient_id": "ARCHIVED_PROJECT_001"},
    )
    assert denied_archived_write.status_code == 409


def test_project_lifecycle_requires_workspace_owner_and_clinician_role(client):
    admin = _register_admin(client)
    owner = _create_user(client, admin["access_token"], "project-lifecycle@cellforge.test", "clinician")
    viewer = _create_user(client, admin["access_token"], "project-viewer@cellforge.test", "viewer")
    outsider = _create_user(client, admin["access_token"], "project-other@cellforge.test", "clinician")
    owner_token = _login(client, owner["email"])["access_token"]
    viewer_token = _login(client, viewer["email"])["access_token"]
    outsider_token = _login(client, outsider["email"])["access_token"]

    workspace = client.post(
        "/api/v1/workspaces",
        headers=_headers(owner_token),
        json={"name": "Project lifecycle workspace"},
    ).json()
    payload = {"workspace_id": workspace["workspace_id"], "name": "Lifecycle project"}

    no_permission = client.post("/api/v1/projects", headers=_headers(viewer_token), json=payload)
    assert no_permission.status_code == 403

    created = client.post("/api/v1/projects", headers=_headers(owner_token), json=payload)
    assert created.status_code == 201, created.text
    project_id = created.json()["project_id"]

    hidden = client.get(
        f"/api/v1/projects/{project_id}",
        headers=_headers(outsider_token),
    )
    assert hidden.status_code == 404

    changed = client.patch(
        f"/api/v1/projects/{project_id}",
        headers=_headers(owner_token),
        json={"description": "Updated lifecycle metadata"},
    )
    assert changed.status_code == 200
    assert changed.json()["description"] == "Updated lifecycle metadata"

    listed = client.get(
        "/api/v1/projects",
        params={"workspace_id": workspace["workspace_id"]},
        headers=_headers(owner_token),
    )
    assert listed.status_code == 200
    assert [item["project_id"] for item in listed.json()] == [project_id]


def test_legacy_password_hash_is_upgraded_after_successful_login(client):
    admin = _register_admin(client)
    created = _create_user(client, admin["access_token"], "legacy@cellforge.test", "clinician")
    salt = "legacy-login-test-salt"
    digest = hashlib.pbkdf2_hmac(
        "sha256", b"strong-initial-password", salt.encode(), 120_000
    ).hex()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.user_id == created["user_id"]).one()
        user.hashed_password = salt + "$" + digest
        db.commit()
    finally:
        db.close()

    logged_in = _login(client, created["email"])
    assert logged_in["access_token"]

    db = SessionLocal()
    try:
        upgraded = db.query(User).filter(User.user_id == created["user_id"]).one()
        assert upgraded.hashed_password.startswith("pbkdf2_sha256$600000$")
        assert verify_password("strong-initial-password", upgraded.hashed_password)
        assert not needs_rehash(upgraded.hashed_password)
    finally:
        db.close()



def test_security_headers_and_metrics_require_admin_when_auth_is_required(client, monkeypatch):
    from barekat_cell_therapy.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "auth_required", True)

    health = client.get("/api/v1/health/live")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert health.headers["Referrer-Policy"] == "no-referrer"
    assert health.headers["Cache-Control"] == "no-store"

    denied = client.get("/metrics")
    assert denied.status_code == 401

    admin = _register_admin(client)
    metrics = client.get("/metrics", headers=_headers(admin["access_token"]))
    assert metrics.status_code == 200
    assert metrics.headers["Cache-Control"] == "no-store"

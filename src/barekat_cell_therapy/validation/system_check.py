"""Integrated-system check, run in a subprocess with a hermetic environment.

The fixture models project ownership explicitly: all authenticated research records,
simulations and audit reads are scoped to a workspace-owned project.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.database import Base, SessionLocal, engine
from barekat_cell_therapy.data.synthetic import TUMOR_ANTIGENS
from barekat_cell_therapy.models import patient as _p  # noqa: F401
from barekat_cell_therapy.models import user as _u  # noqa: F401
from barekat_cell_therapy.models.project import Project  # noqa: F401
from barekat_cell_therapy.models.workspace import Workspace  # noqa: F401
from barekat_cell_therapy.models.user import AuditLog

P = "/api/v1"
PW = "validation-only-password"


def _hdr(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _user(client, admin_token, email, role, *, bootstrap_token: str | None = None):
    if admin_token:
        # Use the dedicated administrator endpoint for managed accounts. This
        # verifies the real RBAC contract instead of relying on public signup.
        response = client.post(
            f"{P}/auth/users",
            json={
                "email": email,
                "full_name": email.split("@", 1)[0],
                "password": PW,
                "role": role,
            },
            headers=_hdr(admin_token),
        )
    else:
        headers = {"X-Bootstrap-Token": bootstrap_token} if bootstrap_token else {}
        response = client.post(
            f"{P}/auth/register",
            json={"email": email, "password": PW, "role": role},
            headers=headers or None,
        )
    if response.status_code != 201:
        raise RuntimeError(f"Could not create validation user {email}: {response.status_code} {response.text}")
    login = client.post(f"{P}/auth/login", json={"email": email, "password": PW})
    if login.status_code != 200:
        raise RuntimeError(f"Could not sign in validation user {email}: {login.status_code} {login.text}")
    if login.json().get("role") != role:
        raise RuntimeError(
            f"Validation user {email} received role {login.json().get('role')!r}; expected {role!r}"
        )
    return login.json()


def _create_project(client, token: str, suffix: str) -> str:
    headers = _hdr(token)
    workspace = client.post(
        f"{P}/workspaces",
        json={"name": f"Validation workspace {suffix}", "description": "Synthetic validation only"},
        headers=headers,
    )
    if workspace.status_code != 201:
        raise RuntimeError(f"Workspace setup failed: {workspace.status_code} {workspace.text}")
    project = client.post(
        f"{P}/projects",
        json={"workspace_id": workspace.json()["workspace_id"], "name": f"Validation project {suffix}"},
        headers=headers,
    )
    if project.status_code != 201:
        raise RuntimeError(f"Project setup failed: {project.status_code} {project.text}")
    return project.json()["project_id"]


def _patient_payload(rng, pid, project_id):
    return {
        "project_id": project_id,
        "patient_id": pid,
        "hla_profile": [{"allele": "HLA-A*02:01", "copies": int(rng.integers(0, 3))}],
        "antigen_expression": [
            {"antigen": antigen, "expression_pct": float(np.clip(rng.gamma(2, 15), 0, 100))}
            for antigen in TUMOR_ANTIGENS
        ],
    }


def main() -> None:
    Base.metadata.create_all(engine)
    client = TestClient(create_app())
    rng = np.random.default_rng(1)

    bootstrap_token = os.environ.get("BOOTSTRAP_ADMIN_TOKEN")
    if not bootstrap_token:
        raise RuntimeError("BOOTSTRAP_ADMIN_TOKEN must be set for isolated validation")
    admin = _user(
        client, None, "admin@trl5.test", "admin", bootstrap_token=bootstrap_token
    )  # isolated bootstrap user
    clin = _user(client, admin["access_token"], "clin@trl5.test", "clinician")
    sci = _user(client, admin["access_token"], "sci@trl5.test", "scientist")
    reader = _user(client, admin["access_token"], "reader@trl5.test", "clinician")
    # Self-registration asking for admin must be downgraded to viewer.
    client.post(
        f"{P}/auth/register", json={"email": "evil@trl5.test", "password": PW, "role": "admin"}
    )
    evil = client.post(f"{P}/auth/login", json={"email": "evil@trl5.test", "password": PW}).json()

    hc = _hdr(clin["access_token"])
    hs = _hdr(sci["access_token"])
    hr = _hdr(reader["access_token"])
    clinician_project = _create_project(client, clin["access_token"], "clinician")
    scientist_project = _create_project(client, sci["access_token"], "scientist")
    reader_project = _create_project(client, reader["access_token"], "reader")

    pl = _patient_payload(rng, "RBAC_1", clinician_project)
    reader_patient = _patient_payload(rng, "RBAC_READER_1", reader_project)
    reader_created = client.post(f"{P}/patients/", json=reader_patient, headers=hr)
    if reader_created.status_code != 201:
        raise RuntimeError(f"Reader fixture patient creation failed: {reader_created.status_code} {reader_created.text}")
    reader_role_change = client.patch(
        f"{P}/auth/users/{reader['user_id']}/role",
        headers=_hdr(admin["access_token"]),
        json={"role": "viewer"},
    )
    if reader_role_change.status_code != 200:
        raise RuntimeError(f"Reader role change failed: {reader_role_change.status_code} {reader_role_change.text}")
    hr_viewer = _hdr(reader["access_token"])

    checks = {
        "anonymous_blocked": client.post(f"{P}/patients/", json=pl).status_code == 401,
        "self_register_downgraded": evil["role"] == "viewer",
        "viewer_cannot_write": client.post(
            f"{P}/patients/", json=pl, headers=_hdr(evil["access_token"])
        ).status_code == 403,
        "clinician_can_write": client.post(f"{P}/patients/", json=pl, headers=hc).status_code
        == 201,
        "viewer_can_read_owned_project": client.get(
            f"{P}/patients/RBAC_READER_1",
            params={"project_id": reader_project},
            headers=hr_viewer,
        ).status_code
        == 200,
        "clinician_blocked_from_audit": client.get(f"{P}/audit/", headers=hc).status_code == 403,
        "scientist_reads_owned_project_audit": client.get(
            f"{P}/audit/",
            params={"project_id": scientist_project},
            headers=hs,
        ).status_code
        == 200,
        "bad_token_rejected": client.get(
            f"{P}/patients/RBAC_1",
            params={"project_id": clinician_project},
            headers=_hdr("garbage"),
        ).status_code
        == 401,
        "duplicate_patient_409": client.post(f"{P}/patients/", json=pl, headers=hc).status_code
        == 409,
        "unknown_patient_404": client.post(
            f"{P}/therapy/plan",
            json={"project_id": clinician_project, "patient_id": "NOPE"},
            headers=hc,
        ).status_code
        == 404,
        "invalid_payload_422": client.post(
            f"{P}/patients/",
            json={
                "project_id": clinician_project,
                "patient_id": "X",
                "antigen_expression": [{"antigen": "CD19", "expression_pct": 500}],
            },
            headers=hc,
        ).status_code
        == 422,
    }

    n = 30
    lat, ok, ml = [], 0, 0
    for i in range(n):
        pid = f"VAL_{i:03d}"
        client.post(
            f"{P}/patients/",
            json=_patient_payload(rng, pid, clinician_project),
            headers=hc,
        )
        t = time.perf_counter()
        response = client.post(
            f"{P}/therapy/plan",
            json={"project_id": clinician_project, "patient_id": pid},
            headers=hc,
        )
        lat.append(time.perf_counter() - t)
        if response.status_code == 201:
            sim = response.json()["simulation"]
            got = client.get(
                f"{P}/simulations/{sim['simulation_id']}",
                params={"project_id": clinician_project},
                headers=hc,
            )
            if got.status_code == 200:
                ok += 1
            ml += sim["inference_source"] == "ml_model"

    def concurrent_plan(i):
        response = client.post(
            f"{P}/therapy/plan",
            json={"project_id": clinician_project, "patient_id": f"VAL_{i % n:03d}"},
            headers=hc,
        )
        return response.status_code == 201

    with ThreadPoolExecutor(8) as executor:
        concurrent = list(executor.map(concurrent_plan, range(24)))

    with SessionLocal() as db:
        by_action: dict[str, int] = {}
        for (action,) in db.query(AuditLog.action).all():
            by_action[action] = by_action.get(action, 0) + 1
    plans = by_action.get("simulation.run", 0)
    audit_per_plan = (
        by_action.get("design.create", 0)
        + by_action.get("simulation.run", 0)
        + by_action.get("protocol.create", 0)
    ) / max(plans, 1)

    print(
        json.dumps(
            {
                "rbac_checks": checks,
                "rbac_pass_fraction": sum(checks.values()) / len(checks),
                "n_plans": n,
                "success_rate": ok / n,
                "ml_model_fraction": ml / n,
                "latency_p50_s": round(float(np.percentile(lat, 50)), 4),
                "latency_p95_s": round(float(np.percentile(lat, 95)), 4),
                "concurrent_success_rate": sum(concurrent) / len(concurrent),
                "audit_actions": by_action,
                "audit_events_per_plan": round(audit_per_plan, 3),
            }
        )
    )


if __name__ == "__main__":
    main()

"""Integrated-system check, run in a subprocess with a hermetic environment.

Environment (set by the runner): DATABASE_URL=sqlite, STORAGE_BACKEND=local, MODEL_PATH=<trained
model dir>, AUTH_REQUIRED=true. Prints one JSON document on the last stdout line.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.database import Base, SessionLocal, engine
from barekat_cell_therapy.data.synthetic import TUMOR_ANTIGENS
from barekat_cell_therapy.models import patient as _p  # noqa: F401  (register tables)
from barekat_cell_therapy.models import user as _u  # noqa: F401
from barekat_cell_therapy.models.user import AuditLog

P = "/api/v1"
PW = "pw-123456"


def _hdr(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _user(client, admin_token, email, role):
    client.post(
        f"{P}/auth/register",
        json={"email": email, "password": PW, "role": role},
        headers=_hdr(admin_token) if admin_token else None,
    )
    return client.post(f"{P}/auth/login", json={"email": email, "password": PW}).json()


def _patient_payload(rng, pid):
    return {
        "patient_id": pid,
        "hla_profile": [
            {"allele": "HLA-A*02:01", "copies": int(rng.integers(0, 3))},
            {"allele": "HLA-DRB1*01:01", "copies": int(rng.integers(0, 3))},
        ],
        "antigen_expression": [
            {"antigen": a, "expression_pct": float(np.clip(rng.gamma(2, 15), 0, 100))}
            for a in TUMOR_ANTIGENS
        ],
    }


def main() -> None:
    Base.metadata.create_all(engine)
    client = TestClient(create_app())
    rng = np.random.default_rng(1)

    admin = _user(client, None, "admin@trl5.test", "admin")  # bootstrap user
    clin = _user(client, admin["access_token"], "clin@trl5.test", "clinician")
    sci = _user(client, admin["access_token"], "sci@trl5.test", "scientist")
    # self-registration asking for admin must be downgraded to viewer
    client.post(
        f"{P}/auth/register", json={"email": "evil@trl5.test", "password": PW, "role": "admin"}
    )
    evil = client.post(f"{P}/auth/login", json={"email": "evil@trl5.test", "password": PW}).json()

    pl = _patient_payload(rng, "RBAC_1")
    hc, hv, hs = _hdr(clin["access_token"]), _hdr(evil["access_token"]), _hdr(sci["access_token"])
    ha = _hdr(admin["access_token"])
    patient_created = client.post(f"{P}/patients/", json=pl, headers=hc)
    if patient_created.status_code == 201:
        viewer_grant = client.post(
            f"{P}/patients/RBAC_1/access",
            json={"user_id": evil["user_id"], "permission": "read"},
            headers=ha,
        )
        scientist_grant = client.post(
            f"{P}/patients/RBAC_1/access",
            json={"user_id": sci["user_id"], "permission": "manage"},
            headers=ha,
        )
    else:
        viewer_grant = scientist_grant = None
    grant_diagnostics = {
        "patient_create_status": patient_created.status_code,
        "viewer_grant_status": viewer_grant.status_code if viewer_grant is not None else None,
        "scientist_grant_status": scientist_grant.status_code if scientist_grant is not None else None,
        "viewer_grant_detail": viewer_grant.json() if viewer_grant is not None else None,
        "scientist_grant_detail": scientist_grant.json() if scientist_grant is not None else None,
    }
    bad_antigen = {
        "patient_id": "X",
        "antigen_expression": [{"antigen": "CD19", "expression_pct": 500}],
    }
    checks = {
        "anonymous_blocked": client.post(f"{P}/patients/", json=pl).status_code == 401,
        "self_register_downgraded": evil["role"] == "viewer",
        "viewer_cannot_write": client.post(f"{P}/patients/", json=pl, headers=hv).status_code
        == 403,
        "clinician_can_write": patient_created.status_code == 201,
        "viewer_grant_succeeds": viewer_grant is not None and viewer_grant.status_code == 201,
        "scientist_grant_succeeds": scientist_grant is not None and scientist_grant.status_code == 201,
        "viewer_can_read": client.get(f"{P}/patients/RBAC_1", headers=hv).status_code == 200,
        "clinician_blocked_from_audit": client.get(f"{P}/audit/", headers=hc).status_code == 403,
        "scientist_blocked_from_audit": client.get(f"{P}/audit/", headers=hs).status_code == 403,
        "admin_reads_audit": client.get(f"{P}/audit/", headers=ha).status_code == 200,
        "bad_token_rejected": client.get(
            f"{P}/patients/RBAC_1", headers=_hdr("garbage")
        ).status_code
        == 401,
        "duplicate_patient_409": client.post(f"{P}/patients/", json=pl, headers=hc).status_code
        == 409,
        "unknown_patient_404": client.post(
            f"{P}/therapy/plan", json={"patient_id": "NOPE"}, headers=hs
        ).status_code
        == 404,
        "clinician_blocked_from_research_workflow": client.post(
            f"{P}/therapy/plan", json={"patient_id": "RBAC_1"}, headers=hc
        ).status_code
        == 403,
        "clinician_blocked_from_design_read": client.get(
            f"{P}/designs/NO_SUCH_DESIGN", headers=hc
        ).status_code
        == 403,
        "clinician_blocked_from_simulation_read": client.get(
            f"{P}/simulations/NO_SUCH_SIMULATION", headers=hc
        ).status_code
        == 403,
        "clinician_blocked_from_job_read": client.get(
            f"{P}/jobs/NO_SUCH_JOB", headers=hc
        ).status_code
        == 403,
        "clinician_blocked_from_model_registry": client.get(
            f"{P}/ml/registry", headers=hc
        ).status_code
        == 403,
        "scientist_can_read_model_registry": client.get(
            f"{P}/ml/registry", headers=hs
        ).status_code
        == 200,
        "invalid_payload_422": client.post(
            f"{P}/patients/", json=bad_antigen, headers=hc
        ).status_code
        == 422,
    }

    n = 30
    lat, ok, ml = [], 0, 0
    for i in range(n):
        pid = f"VAL_{i:03d}"
        created = client.post(f"{P}/patients/", json=_patient_payload(rng, pid), headers=hc)
        if created.status_code == 201:
            grant = client.post(
                f"{P}/patients/{pid}/access",
                json={"user_id": sci["user_id"], "permission": "manage"},
                headers=ha,
            )
            if grant.status_code != 201:
                raise RuntimeError(f"Unable to grant TRL-5 scientist access to {pid}: {grant.status_code}")
        t = time.perf_counter()
        r = client.post(f"{P}/therapy/plan", json={"patient_id": pid}, headers=hs)
        lat.append(time.perf_counter() - t)
        if r.status_code == 201:
            sim = r.json()["simulation"]
            got = client.get(f"{P}/simulations/{sim['simulation_id']}", headers=hs)
            if got.status_code == 200:
                ok += 1
            ml += sim["inference_source"] == "ml_model_research_only"

    # Use a fresh development middleware instance so this capacity check measures
    # concurrent application handling rather than exhausting the per-IP minute bucket
    # with all setup/read requests made earlier in this same validation process.
    concurrent_client = TestClient(create_app())

    def concurrent_plan(i):
        response = concurrent_client.post(
            f"{P}/therapy/plan",
            json={"patient_id": f"VAL_{i % n:03d}"},
            headers=hs,
        )
        return response.status_code

    with ThreadPoolExecutor(8) as ex:
        concurrent_statuses = list(ex.map(concurrent_plan, range(24)))
    concurrent_status_counts: dict[str, int] = {}
    for status_code in concurrent_statuses:
        key = str(status_code)
        concurrent_status_counts[key] = concurrent_status_counts.get(key, 0) + 1
    concurrent_success_rate = sum(code == 201 for code in concurrent_statuses) / len(concurrent_statuses)

    with SessionLocal() as db:
        by_action: dict[str, int] = {}
        for (a,) in db.query(AuditLog.action).all():
            by_action[a] = by_action.get(a, 0) + 1
    plans = by_action.get("simulation.run", 0)
    # every plan must leave one design, one simulation and one protocol audit row
    audit_per_plan = (
        by_action.get("design.create", 0)
        + by_action.get("simulation.run", 0)
        + by_action.get("protocol.create", 0)
    ) / max(plans, 1)

    print(
        json.dumps(
            {
                "rbac_checks": checks,
                "grant_diagnostics": grant_diagnostics,
                "rbac_pass_fraction": sum(checks.values()) / len(checks),
                "n_plans": n,
                "success_rate": ok / n,
                "ml_model_fraction": ml / n,
                "latency_p50_s": round(float(np.percentile(lat, 50)), 4),
                "latency_p95_s": round(float(np.percentile(lat, 95)), 4),
                "concurrent_success_rate": concurrent_success_rate,
                "concurrent_http_status_counts": concurrent_status_counts,
                "audit_actions": by_action,
                "audit_events_per_plan": round(audit_per_plan, 3),
            }
        )
    )


if __name__ == "__main__":
    main()

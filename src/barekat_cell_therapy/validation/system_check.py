"""Integrated-system check, run in a subprocess with a hermetic environment.

Environment (set by the runner): DATABASE_URL=sqlite, STORAGE_BACKEND=local, MODEL_PATH=<trained
model dir>, AUTH_REQUIRED=true. Prints one JSON document on the last stdout line.
"""

from __future__ import annotations

import json
import re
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


def _human_challenge_headers(client) -> dict:
    """Get and solve the same one-time server challenge used by the dashboard."""
    response = client.get(f"{P}/auth/challenge")
    if response.status_code != 200:
        raise RuntimeError(
            f"Human-verification challenge issuance failed: {response.status_code}"
        )
    challenge = response.json()
    operands = re.search(r"([0-9]{2})\s*\+\s*([0-9]{2})", challenge.get("question", ""))
    if not operands:
        raise RuntimeError("Human-verification challenge format was invalid")
    return {
        "X-Human-Challenge-ID": challenge["challenge_id"],
        "X-Human-Challenge-Answer": str(int(operands.group(1)) + int(operands.group(2))),
    }


def _user(client, admin_token, email, role):
    headers = _hdr(admin_token) if admin_token else {}
    if not admin_token:
        headers.update(_human_challenge_headers(client))
    registered = client.post(
        f"{P}/auth/register",
        json={"email": email, "password": PW, "role": role},
        headers=headers,
    )
    if registered.status_code != 201:
        raise RuntimeError(
            f"Test user registration failed for {email}: "
            f"{registered.status_code} {registered.text[:500]}"
        )
    logged_in = client.post(
        f"{P}/auth/login",
        json={"email": email, "password": PW},
        headers=_human_challenge_headers(client),
    )
    if logged_in.status_code != 200 or not logged_in.json().get("access_token"):
        raise RuntimeError(
            f"Test user login failed for {email}: "
            f"{logged_in.status_code} {logged_in.text[:500]}"
        )
    return logged_in.json()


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
        f"{P}/auth/register",
        json={"email": "evil@trl5.test", "password": PW, "role": "admin"},
        headers=_human_challenge_headers(client),
    )
    evil = client.post(
        f"{P}/auth/login",
        json={"email": "evil@trl5.test", "password": PW},
        headers=_human_challenge_headers(client),
    ).json()

    pl = _patient_payload(rng, "CFP_00000000000000000000000000000001")
    hc, hv, hs = _hdr(clin["access_token"]), _hdr(evil["access_token"]), _hdr(sci["access_token"])
    ha = _hdr(admin["access_token"])
    bad_antigen = {
        "patient_id": "X",
        "antigen_expression": [{"antigen": "CD19", "expression_pct": 500}],
    }
    checks = {
        "anonymous_blocked": client.post(f"{P}/patients/", json=pl).status_code == 401,
        "self_register_downgraded": evil["role"] == "viewer",
        "viewer_cannot_write": client.post(f"{P}/patients/", json=pl, headers=hv).status_code
        == 403,
        "clinician_can_write": client.post(f"{P}/patients/", json=pl, headers=hc).status_code
        == 201,
        "viewer_cannot_read_patient_profile": client.get(
            f"{P}/patients/CFP_00000000000000000000000000000001", headers=hv
        ).status_code
        == 404,
        "clinician_can_read_patient_profile": client.get(
            f"{P}/patients/CFP_00000000000000000000000000000001", headers=hc
        ).status_code
        == 200,
        "clinician_blocked_from_audit": client.get(f"{P}/audit/", headers=hc).status_code == 403,
        "scientist_blocked_from_audit": client.get(f"{P}/audit/", headers=hs).status_code == 403,
        "admin_reads_audit": client.get(f"{P}/audit/", headers=ha).status_code == 200,
        "bad_token_rejected": client.get(
            f"{P}/patients/CFP_00000000000000000000000000000001", headers=_hdr("garbage")
        ).status_code
        == 401,
        "duplicate_patient_409": client.post(f"{P}/patients/", json=pl, headers=hc).status_code
        == 409,
        "unknown_patient_404": client.post(
            f"{P}/therapy/plan", json={"patient_id": "CFP_ffffffffffffffffffffffffffffffff"}, headers=hs
        ).status_code
        == 404,
        "clinician_blocked_from_research_workflow": client.post(
            f"{P}/therapy/plan", json={"patient_id": "CFP_00000000000000000000000000000001"}, headers=hc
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

    # Patient ownership is not implied by a platform role. The admin explicitly
    # grants the scientist manage access before model-dependent research tasks.
    rbac_grant = client.post(
        f"{P}/patients/CFP_00000000000000000000000000000001/access",
        json={"user_id": sci["user_id"], "permission": "manage"},
        headers=ha,
    )
    checks["admin_can_grant_scientist_patient_access"] = rbac_grant.status_code == 201

    n = 30
    lat, ok, ml = [], 0, 0
    for i in range(n):
        pid = f"CFP_{i + 1000:032x}"
        created = client.post(f"{P}/patients/", json=_patient_payload(rng, pid), headers=hc)
        # Provision the synthetic performance fixture through the same grant service
        # rather than consuming the per-IP HTTP rate budget with 30 extra admin calls.
        from barekat_cell_therapy.services.patient_access import grant_patient_access

        if created.status_code == 201:
            with SessionLocal() as db:
                grant_patient_access(db, pid, sci["user_id"], admin["user_id"], "manage")
        t = time.perf_counter()
        if created.status_code != 201:
            r = None
        else:
            r = client.post(f"{P}/therapy/plan", json={"patient_id": pid}, headers=hs)
        lat.append(time.perf_counter() - t)
        if r is not None and r.status_code == 201:
            sim = r.json()["simulation"]
            got = client.get(f"{P}/simulations/{sim['simulation_id']}", headers=hs)
            if got.status_code == 200:
                ok += 1
            ml += sim["inference_source"] == "ml_model_research_only"

    def concurrent_plan(i):
        r = client.post(f"{P}/therapy/plan", json={"patient_id": f"CFP_{(i % n) + 1000:032x}"}, headers=hs)
        return r.status_code == 201

    with ThreadPoolExecutor(8) as ex:
        conc = list(ex.map(concurrent_plan, range(24)))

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
                "rbac_pass_fraction": sum(checks.values()) / len(checks),
                "n_plans": n,
                "success_rate": ok / n,
                "ml_model_fraction": ml / n,
                "latency_p50_s": round(float(np.percentile(lat, 50)), 4),
                "latency_p95_s": round(float(np.percentile(lat, 95)), 4),
                "concurrent_success_rate": sum(conc) / len(conc),
                "audit_actions": by_action,
                "audit_events_per_plan": round(audit_per_plan, 3),
            }
        )
    )


if __name__ == "__main__":
    main()

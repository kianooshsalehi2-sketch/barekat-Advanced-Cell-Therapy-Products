"""Integrated research-dashboard smoke check without account/authentication flows."""

from __future__ import annotations

import json
from fastapi.testclient import TestClient
from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.database import Base, engine
from barekat_cell_therapy.models import patient as _patient_models  # noqa: F401
from barekat_cell_therapy.models.audit import AuditLog  # noqa: F401


def main() -> None:
    Base.metadata.create_all(engine)
    client = TestClient(create_app())
    checks = {
        "dashboard_served": client.get("/dashboard/").status_code == 200,
        "health_ready_endpoint_reachable": client.get("/api/v1/health/ready").status_code in {200, 503},
        "governance_endpoint_public": client.get("/api/v1/ml/governance").status_code == 200,
        "model_registry_public": client.get("/api/v1/ml/registry").status_code == 200,
        "auth_routes_removed": client.post("/api/v1/auth/login", json={}).status_code == 404,
    }
    print(json.dumps({"dashboard_checks": checks, "pass_fraction": sum(checks.values()) / len(checks)}))


if __name__ == "__main__":
    main()

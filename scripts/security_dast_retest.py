#!/usr/bin/env python3
"""Run isolated application-layer DAST probes against the FastAPI app.

Uses only synthetic records and a temporary SQLite database/storage directory.
This is an internal automated DAST harness, not an independent penetration test.
"""

from __future__ import annotations

import jwt
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

WORK = Path(tempfile.mkdtemp(prefix="cellforge-security-dast-"))
DB = WORK / "dast.db"
UPLOADS = WORK / "uploads"
DATASETS = WORK / "datasets"
MODELS = WORK / "models"
TOKEN = "cellforge-dast-bootstrap-token-2026-12-18-0123456789"
SECRET = "cellforge-dast-only-secret-2026-12-18-0123456789-abcdefgh"

os.environ.update(
    {
        "APP_ENV": "development",
        "DEBUG": "false",
        "AUTH_REQUIRED": "true",
        "SECRET_KEY": SECRET,
        "BOOTSTRAP_ADMIN_TOKEN": TOKEN,
        "REGISTRATION_ENABLED": "false",
        "PHI_ENCRYPTION_ENABLED": "false",
        "DATABASE_URL": f"sqlite:///{DB.as_posix()}",
        "STORAGE_BACKEND": "local",
        "LOCAL_STORAGE_DIR": str(UPLOADS),
        "DATASET_DIR": str(DATASETS),
        "MODEL_PATH": str(MODELS),
        "MAX_DATASET_BYTES": "50000000",
        "METRICS_ENABLED": "true",
    }
)
# Import the application only after setting the isolated test environment above.
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from barekat_cell_therapy.api.main import app  # noqa: E402
from barekat_cell_therapy.core.config import Settings, get_settings  # noqa: E402
from barekat_cell_therapy.core.database import Base, engine  # noqa: E402
from barekat_cell_therapy.core.security import ALGORITHM, hash_password  # noqa: E402
from barekat_cell_therapy.core.storage import StorageService  # noqa: E402
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data  # noqa: E402
from barekat_cell_therapy.models.user import User  # noqa: E402

RESULTS: dict[str, dict] = {}


def check(name: str, ok: bool, detail=None, severity: str | None = None) -> None:
    RESULTS[name] = {"pass": bool(ok), "detail": detail, "severity": severity}


def main() -> int:
    DATASETS.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)

    admin_payload = {
        "email": "dast-admin@example.invalid",
        "password": "NotARealPassword-123",
        "full_name": "DAST Admin",
        "role": "admin",
    }
    viewer_payload = {
        "email": "dast-viewer@example.invalid",
        "password": "NotARealPassword-123",
        "full_name": "DAST Viewer",
        "role": "viewer",
    }

    try:
        with TestClient(app) as client:
            r = client.get("/docs")
            check("docs_hidden", r.status_code == 404, r.status_code)
            r = client.get("/openapi.json")
            check("openapi_hidden", r.status_code == 404, r.status_code)
            r = client.get("/metrics")
            check("anonymous_metrics_denied", r.status_code == 401, r.status_code)
            r = client.get("/api/v1/health/live")
            check("health_live", r.status_code == 200, r.status_code)

            r = client.post("/api/v1/auth/register", json=admin_payload)
            check("bootstrap_without_token_denied", r.status_code == 403, r.status_code)
            r = client.post(
                "/api/v1/auth/register",
                json=admin_payload,
                headers={"X-Bootstrap-Token": "incorrect-token"},
            )
            check("bootstrap_wrong_token_denied", r.status_code == 403, r.status_code)
            r = client.post(
                "/api/v1/auth/register",
                json=admin_payload,
                headers={"X-Bootstrap-Token": TOKEN},
            )
            check("bootstrap_valid_token_allowed", r.status_code == 201, r.status_code)

            r = client.post(
                "/api/v1/auth/login",
                json={"email": admin_payload["email"], "password": admin_payload["password"]},
            )
            admin_ok = r.status_code == 200
            check("admin_login", admin_ok, r.status_code)
            admin_token = r.json().get("access_token", "") if admin_ok else ""
            admin_headers = {"Authorization": f"Bearer {admin_token}"} if admin_token else {}

            # Registration is disabled: known and unknown addresses must be indistinguishable.
            r_known = client.post(
                "/api/v1/auth/register",
                json={"email": admin_payload["email"], "password": "NotARealPassword-123", "role": "viewer"},
            )
            r_unknown = client.post(
                "/api/v1/auth/register",
                json={"email": "never-registered@example.invalid", "password": "NotARealPassword-123", "role": "viewer"},
            )
            check(
                "registration_email_enumeration_prevented",
                r_known.status_code == r_unknown.status_code == 403
                and r_known.json() == r_unknown.json(),
                {"known": r_known.status_code, "unknown": r_unknown.status_code},
            )

            r = client.get("/metrics", headers=admin_headers)
            check("admin_metrics_allowed", r.status_code == 200, r.status_code)
            r = client.get("/api/v1/ml/registry", headers=admin_headers)
            check("admin_registry_allowed", r.status_code == 200, r.status_code)
            r = client.get("/api/v1/audit/", headers=admin_headers)
            check("admin_audit_allowed", r.status_code == 200, r.status_code)

            r = client.post("/api/v1/auth/register", json=viewer_payload, headers=admin_headers)
            check("admin_creates_viewer", r.status_code == 201, r.status_code)
            r = client.post(
                "/api/v1/auth/login",
                json={"email": viewer_payload["email"], "password": viewer_payload["password"]},
            )
            viewer_ok = r.status_code == 200
            check("viewer_login", viewer_ok, r.status_code)
            viewer_token = r.json().get("access_token", "") if viewer_ok else ""
            viewer_headers = {"Authorization": f"Bearer {viewer_token}"} if viewer_token else {}

            patient_id = "DAST_ADMIN_PATIENT"
            r = client.post(
                "/api/v1/patients/",
                json={"patient_id": patient_id, "hla_profile": [], "antigen_expression": []},
                headers=admin_headers,
            )
            check("admin_patient_create", r.status_code == 201, r.status_code)
            r = client.get(f"/api/v1/patients/{patient_id}", headers=viewer_headers)
            check("viewer_patient_read_denied", r.status_code == 403, r.status_code)
            r = client.get(f"/api/v1/patients/{patient_id}", headers=admin_headers)
            check("admin_patient_read_allowed", r.status_code == 200, r.status_code)
            r = client.get("/metrics", headers=viewer_headers)
            check("viewer_metrics_denied", r.status_code == 403, r.status_code)
            r = client.post(
                "/api/v1/patients/",
                json={"patient_id": "DAST_VIEWER_PATIENT", "hla_profile": [], "antigen_expression": []},
                headers=viewer_headers,
            )
            check("viewer_patient_create_denied", r.status_code == 403, r.status_code)
            r = client.get("/api/v1/ml/registry", headers=viewer_headers)
            check("viewer_model_registry_metadata", r.status_code == 200, r.status_code)

            r = client.post(
                "/api/v1/patients/",
                json={"patient_id": "../../outside", "hla_profile": [], "antigen_expression": []},
                headers=admin_headers,
            )
            check("patient_path_traversal_rejected", r.status_code == 422, r.status_code)

            approved = DATASETS / "approved_dast_dataset.csv"
            generate_cell_therapy_data(n_patients=60, seed=19).to_csv(approved, index=False)
            r = client.post(
                "/api/v1/ml/evaluate",
                params={"csv_path": str(approved)},
                headers=admin_headers,
            )
            check("approved_dataset_allowed", r.status_code == 200, r.status_code)

            outside = WORK / "outside_dast_dataset.csv"
            generate_cell_therapy_data(n_patients=60, seed=20).to_csv(outside, index=False)
            r = client.post(
                "/api/v1/ml/evaluate",
                params={"csv_path": str(outside)},
                headers=admin_headers,
            )
            check("external_dataset_blocked", r.status_code == 400, r.status_code)

            storage = StorageService()
            try:
                storage._write_local(b"canary", "../outside-storage-canary.json")
                blocked = False
            except ValueError:
                blocked = True
            check("storage_write_traversal_blocked", blocked, blocked)

            try:
                storage.download_bytes("../outside-storage-canary.json")
                blocked = False
            except ValueError:
                blocked = True
            check("storage_read_traversal_blocked", blocked, blocked)

            try:
                Settings(app_env="production", secret_key="Z" * 48, auth_required=True)
                blocked = False
            except ValueError as exc:
                blocked = "PHI encryption must be enabled" in str(exc)
            check("production_blocked_without_phi_encryption", blocked, blocked)

            with Session(engine) as db:
                check("fresh_dast_database", db.query(User).count() == 2, db.query(User).count())

            r = client.get("/api/v1/auth/me")
            check("anonymous_auth_me_denied", r.status_code == 401, r.status_code)

            r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer malformed.token"})
            check("malformed_bearer_denied", r.status_code == 401, r.status_code)

            expired = jwt.encode(
                {
                    "sub": "USR_DOES_NOT_EXIST",
                    "role": "admin",
                    "email": "expired@example.invalid",
                    "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
                },
                SECRET,
                algorithm=ALGORITHM,
            )
            r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
            check("expired_jwt_denied", r.status_code == 401, r.status_code)

            # Unknown accounts and wrong passwords return the same public error.
            wrong = client.post(
                "/api/v1/auth/login",
                json={"email": admin_payload["email"], "password": "DefinitelyWrong-123"},
            )
            unknown = client.post(
                "/api/v1/auth/login",
                json={"email": "no-such-user@example.invalid", "password": "DefinitelyWrong-123"},
            )
            check(
                "login_account_enumeration_prevented",
                wrong.status_code == unknown.status_code == 401
                and wrong.json() == unknown.json(),
                {"known_wrong_password": wrong.status_code, "unknown_email": unknown.status_code},
            )

            # The bootstrap credential cannot be reused after the first account exists.
            r = client.post(
                "/api/v1/auth/register",
                json={"email": "bootstrap-reuse@example.invalid", "password": "NotARealPassword-123", "role": "admin"},
                headers={"X-Bootstrap-Token": TOKEN},
            )
            check("bootstrap_token_reuse_denied", r.status_code == 403, r.status_code)

            # Even with viewer self-registration enabled in a test scenario, role elevation is denied.
            settings = get_settings()
            previous_registration = settings.registration_enabled
            settings.registration_enabled = True
            try:
                r = client.post(
                    "/api/v1/auth/register",
                    json={"email": "viewer-cannot-elevate@example.invalid", "password": "NotARealPassword-123", "role": "admin"},
                    headers=viewer_headers,
                )
            finally:
                settings.registration_enabled = previous_registration
            check(
                "viewer_self_registration_cannot_elevate",
                r.status_code == 201 and r.json().get("role") == "viewer",
                {"status": r.status_code, "role": r.json().get("role") if r.status_code == 201 else None},
            )

            # A user disabled after token issuance cannot log in or continue using the old token.
            inactive_email = f"inactive-{uuid4().hex[:8]}@test.invalid"
            inactive_password = "Strong-Test-Password-123"
            inactive_id = f"USR_{uuid4().hex[:10].upper()}"
            with Session(engine) as db:
                db.add(
                    User(
                        user_id=inactive_id,
                        email=inactive_email,
                        full_name="Inactive test account",
                        hashed_password=hash_password(inactive_password),
                        role="viewer",
                        is_active=True,
                    )
                )
                db.commit()

            r = client.post(
                "/api/v1/auth/login",
                json={"email": inactive_email, "password": inactive_password},
            )
            old_token = r.json().get("access_token", "") if r.status_code == 200 else ""
            check("active_test_account_login", r.status_code == 200, r.status_code)

            with Session(engine) as db:
                user = db.query(User).filter(User.user_id == inactive_id).one()
                user.is_active = False
                db.commit()

            r = client.post(
                "/api/v1/auth/login",
                json={"email": inactive_email, "password": inactive_password},
            )
            check("inactive_account_login_denied", r.status_code == 401, r.status_code)
            r = client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {old_token}"},
            )
            check("deactivated_existing_token_denied", r.status_code == 401, r.status_code)

    finally:
        engine.dispose()

    passed = sum(1 for item in RESULTS.values() if item["pass"])
    failed = len(RESULTS) - passed
    failures = {name: item for name, item in RESULTS.items() if not item["pass"]}
    print(
        {
            "tests": len(RESULTS),
            "passed": passed,
            "failed": failed,
            "failures": failures,
            "results": RESULTS,
        }
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        import shutil

        shutil.rmtree(WORK, ignore_errors=True)

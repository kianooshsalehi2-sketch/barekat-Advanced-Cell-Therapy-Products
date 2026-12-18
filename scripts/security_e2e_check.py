"""Black-box security checks against the running staging API."""
from __future__ import annotations

import json
import os
import re
import uuid
import urllib.error
import urllib.request


BASE = os.environ.get("CELLFORGE_BASE_URL", "http://127.0.0.1:8000")
ADMIN_TOKEN = os.environ["CELLFORGE_ADMIN_TOKEN"]
ADMIN_EMAIL = os.environ["CELLFORGE_ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["CELLFORGE_ADMIN_PASSWORD"]
RUN_ID = os.environ["CELLFORGE_SMOKE_ID"]


def request(path: str, *, method: str = "GET", payload: dict | None = None,
            token: str | None = None) -> tuple[int, dict[str, str], bytes]:
    headers = {"Accept": "application/json"}
    data = None
    if path.endswith("/auth/login") or (path.endswith("/auth/register") and token is None):
        challenge_status, _, challenge_body = request("/api/v1/auth/challenge")
        if challenge_status != 200:
            raise RuntimeError("Human-verification challenge could not be issued")
        challenge = json.loads(challenge_body)
        match = re.search(r"([0-9]{2})\s*\+\s*([0-9]{2})", challenge["question"])
        if not match:
            raise RuntimeError("Human-verification challenge format is invalid")
        headers["X-Human-Challenge-ID"] = challenge["challenge_id"]
        headers["X-Human-Challenge-Answer"] = str(int(match.group(1)) + int(match.group(2)))
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers.items()), error.read()


# Operational metrics are available to admins but not anonymous users or viewers.
status, _, _ = request("/metrics")
assert status == 401, ("anonymous metrics access", status)
status, _, _ = request("/metrics", token=ADMIN_TOKEN)
assert status == 200, ("admin metrics access", status)

# A viewer must not access the research model registry or operational metrics.
viewer_email = f"cellforge-viewer-{RUN_ID}@example.test"
status, _, body = request(
    "/api/v1/auth/register",
    method="POST",
    payload={"email": viewer_email, "password": ADMIN_PASSWORD, "role": "viewer"},
    token=ADMIN_TOKEN,
)
assert status == 201, ("viewer registration", status, body.decode("utf-8", "replace"))
status, _, body = request(
    "/api/v1/auth/login",
    method="POST",
    payload={"email": viewer_email, "password": ADMIN_PASSWORD},
)
assert status == 200, ("viewer login", status, body.decode("utf-8", "replace"))
viewer_token = json.loads(body)["access_token"]
status, _, _ = request("/api/v1/ml/registry", token=viewer_token)
assert status == 403, ("viewer registry access", status)
status, _, _ = request("/metrics", token=viewer_token)
assert status == 403, ("viewer metrics access", status)
status, _, _ = request("/api/v1/audit/", token=viewer_token)
assert status == 403, ("viewer audit access", status)

# A failed login must be recorded with a generic reason, not the submitted PII/secrets.
failed_email = f"nonexistent-{RUN_ID}@example.test"
status, _, _ = request(
    "/api/v1/auth/login",
    method="POST",
    payload={"email": failed_email, "password": "intentionally-wrong-credential"},
)
assert status == 401, ("failed login status", status)
status, _, body = request("/api/v1/audit/", token=ADMIN_TOKEN)
assert status == 200, ("admin audit read", status)
audit_rows = json.loads(body)
failed_events = [row for row in audit_rows if row["action"] == "auth.login_failed"]
assert failed_events, "failed login event was not persisted"
serialized_events = json.dumps(failed_events)
assert failed_email not in serialized_events
assert "intentionally-wrong-credential" not in serialized_events

# One admin login happened before this script, followed by viewer login and failed login:
# seven more accepted requests should reach the 10/minute boundary; the next must be denied.
for attempt in range(7):
    status, _, _ = request(
        "/api/v1/auth/login",
        method="POST",
        payload={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert status == 200, ("allowed login attempt", attempt, status)

status, headers, body = request(
    "/api/v1/auth/login",
    method="POST",
    payload={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
)
assert status == 429, ("rate-limit response", status, body.decode("utf-8", "replace"))
assert any(name.lower() == "retry-after" for name in headers), "429 response omitted Retry-After"

def verify_phi_at_rest() -> None:
    # The script runs on the GitHub host, while API containers use Docker DNS names.
    # Supply valid deployment settings for keyring validation, but connect to published loopback ports.
    os.environ["DATABASE_URL"] = (
        f"postgresql+psycopg2://{os.environ['POSTGRES_USER']}:"
        f"{os.environ['POSTGRES_PASSWORD']}@postgres:5432/{os.environ['POSTGRES_DB']}"
    )
    redis_auth = os.environ["REDIS_PASSWORD"]
    os.environ["REDIS_URL"] = f"redis://:{redis_auth}@redis:6379/0"
    os.environ["CELERY_BROKER_URL"] = f"redis://:{redis_auth}@redis:6379/1"
    os.environ["CELERY_RESULT_BACKEND"] = f"redis://:{redis_auth}@redis:6379/2"
    os.environ["S3_ENDPOINT"] = "http://minio:9000"
    os.environ["S3_ACCESS_KEY"] = os.environ["MINIO_ROOT_USER"]
    os.environ["S3_SECRET_KEY"] = os.environ["MINIO_ROOT_PASSWORD"]

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL
    import boto3
    from botocore.client import Config
    from barekat_cell_therapy.core.config import Settings
    from barekat_cell_therapy.core import encryption as encryption_module

    # The GitHub host reads the same .env file as Docker Compose, which also contains
    # infrastructure-only variables not modeled by the application Settings class.
    # Build an isolated, explicit decryption settings object without reading that .env.
    phi_settings = Settings(
        _env_file=None,
        phi_encryption_enabled=True,
        phi_encryption_active_key_id=os.environ["PHI_ENCRYPTION_ACTIVE_KEY_ID"],
        phi_encryption_keys_json=os.environ["PHI_ENCRYPTION_KEYS_JSON"],
    )
    encryption_module.get_settings = lambda: phi_settings
    decrypt_text = encryption_module.decrypt_text

    patient_id = f"CFP_{uuid.uuid4().hex}"
    status, _, body = request(
        "/api/v1/patients/",
        method="POST",
        payload={
            "patient_id": patient_id,
            "hla_profile": [{"allele": "HLA-A*02:01", "copies": 1}],
            "antigen_expression": [
                {"antigen": "CD19", "expression_pct": 80.0},
                {"antigen": "HER2", "expression_pct": 20.0},
            ],
        },
        token=ADMIN_TOKEN,
    )
    assert status == 201, ("PHI patient creation", status, body.decode("utf-8", "replace"))

    status, _, body = request(
        "/api/v1/therapy/plan",
        method="POST",
        payload={"patient_id": patient_id, "car_version": "CARv2"},
        token=ADMIN_TOKEN,
    )
    assert status == 201, ("PHI research plan", status, body.decode("utf-8", "replace"))
    plan = json.loads(body)
    assert plan["simulation"]["clinical_use_allowed"] is False
    assert plan["simulation"]["clinical_narrative"] is None

    db_url = URL.create(
        "postgresql+psycopg2",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host="127.0.0.1",
        port=5432,
        database=os.environ["POSTGRES_DB"],
    )
    engine = create_engine(db_url)
    with engine.connect() as connection:
        patient_row = connection.execute(
            text(
                "SELECT hla_profile_json, antigen_expression_json, best_target_antigen "
                "FROM patients WHERE patient_id=:patient_id"
            ),
            {"patient_id": patient_id},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in patient_row)

        design_row = connection.execute(
            text(
                "SELECT target_antigen, scfv_affinity, costimulatory_domains, design_json "
                "FROM car_designs WHERE design_id=:design_id"
            ),
            {"design_id": plan["design"]["design_id"]},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in design_row)

        simulation_row = connection.execute(
            text(
                "SELECT response_probability, predicted_response, crs_grade, "
                "neurotoxicity_risk, efficacy_score, safety_score, longitudinal_json, explanation_json "
                "FROM simulations WHERE simulation_id=:simulation_id"
            ),
            {"simulation_id": plan["simulation"]["simulation_id"]},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in simulation_row)

        protocol_row = connection.execute(
            text(
                "SELECT vector_type, transduction_efficiency, target_cell_dose, protocol_json "
                "FROM production_protocols WHERE protocol_id=:protocol_id"
            ),
            {"protocol_id": plan["protocol"]["protocol_id"]},
        ).one()
        assert all(value and value.startswith("cfenc:v1:") for value in protocol_row)
    engine.dispose()

    bucket = os.environ.get("S3_BUCKET", "barekat-cell-therapy")
    s3 = boto3.client(
        "s3",
        endpoint_url="http://127.0.0.1:9000",
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
        region_name="us-east-1",
        config=Config(signature_version="s3v4"),
    )
    object_keys = [
        f"profiles/{patient_id}.json",
        f"car-designs/{plan['design']['design_id']}.json",
        f"simulations/{plan['simulation']['simulation_id']}.json",
        f"protocols/{patient_id}/{plan['design']['design_id']}.json",
    ]
    for object_key in object_keys:
        envelope = s3.get_object(Bucket=bucket, Key=object_key)["Body"].read().decode("utf-8")
        assert envelope.startswith("cfenc:v1:")
        restored = decrypt_text(envelope, f"s3-json:{bucket}:{object_key}")
        json.loads(restored)

    print(
        "PHI AT-REST E2E PASS: raw DB fields and S3 objects are AES-GCM envelopes; "
        "API and authenticated object decryption succeed."
    )


print(
    "STAGING SECURITY E2E PASS: admin/viewer RBAC, metrics protection, "
    "sanitized failed-login audit, Redis-backed rate limit."
)

verify_phi_at_rest()

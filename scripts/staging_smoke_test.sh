#!/usr/bin/env bash
set -euo pipefail

ENV_BACKUP=""
HAD_ENV=0
if [[ -f .env ]]; then
  ENV_BACKUP="$(mktemp)"
  cp .env "$ENV_BACKUP"
  HAD_ENV=1
fi
export CONTAINER_UID="$(id -u)"
export CONTAINER_GID="$(id -g)"
STAGING_RUN_ID="${BASHPID}-$(date +%s)"
# Propagate isolation to child recovery and backup/restore scripts as well.
export COMPOSE_PROJECT_NAME="cellforge-smoke-${STAGING_RUN_ID}"
export STAGING_PATIENT_ID="CFP_$(openssl rand -hex 16)"
export CELLFORGE_PATIENT_ID="$STAGING_PATIENT_ID"
# A unique Compose project ensures "down -v" can only remove this disposable run.
COMPOSE=(docker compose --project-name "$COMPOSE_PROJECT_NAME" -f docker-compose.yml -f docker-compose.staging.yml)
STAGING_DATA_DIR="data/staging-smoke-test-${STAGING_RUN_ID}"
export STAGING_MODEL_PATH="/data/${STAGING_DATA_DIR#data/}/models"
restore_env() {
  if [[ "$HAD_ENV" == "1" ]]; then
    cp "$ENV_BACKUP" .env
    rm -f "$ENV_BACKUP"
  else
    rm -f .env
  fi
}
cleanup() {
  "${COMPOSE[@]}" down -v --remove-orphans || true
}
on_exit() {
  local status=$?
  if [[ "$status" -ne 0 ]]; then
    "${COMPOSE[@]}" logs --no-color || true
  fi
  cleanup
  case "${STAGING_DATA_DIR:-}" in
    data/staging-smoke-test-*)
      rm -rf -- "$STAGING_DATA_DIR"
      ;;
  esac
  restore_env
}
trap on_exit EXIT

# Base64url has a wider character alphabet and avoids reserved URI characters
# when the database/Redis credentials are embedded in connection URLs.
export SECRET_KEY="$(openssl rand -base64 48 | tr '+/' '-_' | tr -d '=')"
export POSTGRES_USER="cellforge"
export POSTGRES_PASSWORD="$(openssl rand -base64 36 | tr '+/' '-_' | tr -d '=')"
export POSTGRES_DB="cellforge_staging"
export REDIS_PASSWORD="$(openssl rand -base64 36 | tr '+/' '-_' | tr -d '=')"
export MINIO_ROOT_USER="cellforge"
export MINIO_ROOT_PASSWORD="$(openssl rand -base64 36 | tr '+/' '-_' | tr -d '=')"
export AUTH_TEST_PASSWORD="$(openssl rand -base64 18 | tr '+/' '-_' | tr -d '=')"
export BOOTSTRAP_ADMIN_TOKEN="$(openssl rand -base64 48 | tr '+/' '-_' | tr -d '=')"
export PHI_ENCRYPTION_KEY="$(openssl rand -base64 32 | tr -d '\n')"
export PHI_ENCRYPTION_ACTIVE_KEY_ID="staging-1"
export PHI_ENCRYPTION_KEYS_JSON="$(python -c 'import json,os; print(json.dumps({os.environ["PHI_ENCRYPTION_ACTIVE_KEY_ID"]:os.environ["PHI_ENCRYPTION_KEY"]}))')"

cat > .env <<EOF
APP_ENV=staging
DEBUG=false
AUTH_REQUIRED=true
SECRET_KEY=${SECRET_KEY}
BOOTSTRAP_ADMIN_TOKEN=${BOOTSTRAP_ADMIN_TOKEN}
PHI_ENCRYPTION_ENABLED=true
PHI_ENCRYPTION_ACTIVE_KEY_ID=${PHI_ENCRYPTION_ACTIVE_KEY_ID}
PHI_ENCRYPTION_KEYS_JSON='${PHI_ENCRYPTION_KEYS_JSON}'
POSTGRES_USER=${POSTGRES_USER}
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
POSTGRES_DB=${POSTGRES_DB}
REDIS_PASSWORD=${REDIS_PASSWORD}
MINIO_ROOT_USER=${MINIO_ROOT_USER}
MINIO_ROOT_PASSWORD=${MINIO_ROOT_PASSWORD}
# Make S3 credentials explicit for both Compose services and host-side settings consumers.
S3_ACCESS_KEY=${MINIO_ROOT_USER}
S3_SECRET_KEY=${MINIO_ROOT_PASSWORD}
S3_ENDPOINT=http://minio:9000
S3_BUCKET=barekat-cell-therapy
STORAGE_BACKEND=s3
MODEL_PATH=${STAGING_MODEL_PATH}
RESPONSE_MODEL=response_predictor_v2.pkl
EOF

"${COMPOSE[@]}" config --quiet
"${COMPOSE[@]}" run --rm --no-deps api python -c "from barekat_cell_therapy.core.config import get_settings; s=get_settings(); assert s.s3_access_key == \"cellforge\"; assert len(s.s3_secret_key) >= 32; assert s.phi_encryption_enabled; print(\"STAGING SETTINGS PREFLIGHT PASS: explicit non-default S3 and PHI settings\")"
"${COMPOSE[@]}" build api worker
mkdir -p "$STAGING_DATA_DIR/raw" "$STAGING_DATA_DIR/models"
"${COMPOSE[@]}" run --rm --no-deps api python scripts/generate_data.py --patients 1000 --output /data/${STAGING_DATA_DIR#data/}/raw/synthetic_patients.csv
"${COMPOSE[@]}" run --rm --no-deps api python scripts/train_model.py --input /data/${STAGING_DATA_DIR#data/}/raw/synthetic_patients.csv --output-dir ${STAGING_MODEL_PATH} --data-provenance synthetic_simulator
"${COMPOSE[@]}" up -d postgres redis minio
ready_infra=0
for _ in $(seq 1 60); do
  db_ready=0
  redis_ready=0
  if "${COMPOSE[@]}" exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then db_ready=1; fi
  if "${COMPOSE[@]}" exec -T redis redis-cli -a "$REDIS_PASSWORD" ping 2>/dev/null | grep -q PONG; then redis_ready=1; fi
  if [[ "$db_ready" == "1" && "$redis_ready" == "1" ]]; then ready_infra=1; break; fi
  sleep 2
done
if [[ "$ready_infra" != "1" ]]; then
  "${COMPOSE[@]}" ps
  "${COMPOSE[@]}" logs --no-color
  exit 1
fi
"${COMPOSE[@]}" up --no-deps storage-init
"${COMPOSE[@]}" run --rm --no-deps api alembic upgrade head
"${COMPOSE[@]}" up -d api worker

ready=0
for _ in $(seq 1 60); do
  if curl --fail --silent http://127.0.0.1:8000/api/v1/health/ready > /tmp/cellforge-ready.json; then
    ready=1
    break
  fi
  sleep 2
done
if [[ "$ready" != "1" ]]; then
  "${COMPOSE[@]}" ps
  "${COMPOSE[@]}" logs --no-color
  exit 1
fi

get_human_challenge() {
  local challenge_json
  challenge_json=$(curl --fail --silent --show-error http://127.0.0.1:8000/api/v1/auth/challenge)
  read -r HUMAN_CHALLENGE_ID HUMAN_CHALLENGE_ANSWER < <(
    python -c 'import json,re,sys; c=json.load(sys.stdin); m=re.search(r"([0-9]{2})\s*\+\s*([0-9]{2})", c["question"]); assert m, c; print(c["challenge_id"], int(m.group(1))+int(m.group(2)))' <<< "$challenge_json"
  )
}

USER_EMAIL="cellforge-stage-$(date +%s)@example.test"
REGISTER_PAYLOAD=$(printf '{"email":"%s","password":"%s","role":"admin"}' "$USER_EMAIL" "$AUTH_TEST_PASSWORD")
get_human_challenge
curl --fail --silent --show-error -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "X-Bootstrap-Token: $BOOTSTRAP_ADMIN_TOKEN" \
  -H "X-Human-Challenge-ID: $HUMAN_CHALLENGE_ID" \
  -H "X-Human-Challenge-Answer: $HUMAN_CHALLENGE_ANSWER" \
  -H 'Content-Type: application/json' -d "$REGISTER_PAYLOAD" >/tmp/cellforge-register.json
LOGIN_PAYLOAD=$(printf '{"email":"%s","password":"%s"}' "$USER_EMAIL" "$AUTH_TEST_PASSWORD")
get_human_challenge
LOGIN=$(curl --fail --silent --show-error -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "X-Human-Challenge-ID: $HUMAN_CHALLENGE_ID" \
  -H "X-Human-Challenge-Answer: $HUMAN_CHALLENGE_ANSWER" \
  -H 'Content-Type: application/json' -d "$LOGIN_PAYLOAD")
TOKEN=$(python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])' <<< "$LOGIN")
export CELLFORGE_BASE_URL="http://127.0.0.1:8000"
export CELLFORGE_ADMIN_TOKEN="$TOKEN"
export CELLFORGE_ADMIN_EMAIL="$USER_EMAIL"
export CELLFORGE_ADMIN_PASSWORD="$AUTH_TEST_PASSWORD"
export CELLFORGE_SMOKE_ID="$STAGING_RUN_ID"
python scripts/security_e2e_check.py

# Scoped DAST and TCP surface check: only the local ephemeral staging API.
# Passive ZAP starts at the known 200 readiness endpoint; Nmap checks only loopback TCP/8000.
# The writable report directory is temporary and exists only on this ephemeral CI runner.
mkdir -p artifacts/security-dast
chmod 0777 artifacts/security-dast
docker run --rm --network host -v "$PWD/artifacts/security-dast:/zap/wrk:rw" ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t http://127.0.0.1:8000/api/v1/health/ready -I -J zap-report.json -r zap-report.html
docker run --rm --network host -v "$PWD/artifacts/security-dast:/output:rw" instrumentisto/nmap -sT -Pn --reason -p 8000 127.0.0.1 -oN /output/nmap-localhost-8000.txt
test -s artifacts/security-dast/nmap-localhost-8000.txt
grep -Eq '8000/tcp[[:space:]]+open' artifacts/security-dast/nmap-localhost-8000.txt
chmod 0755 artifacts/security-dast
echo "LOCAL DAST + TCP SURFACE CHECK PASS"

PATIENT_PAYLOAD=$(printf '{"patient_id":"%s","hla_profile":[{"allele":"HLA-A*02:01","copies":1},{"allele":"HLA-DRB1*01:01","copies":1}],"antigen_expression":[{"antigen":"HER2","expression_pct":20.0},{"antigen":"EGFR","expression_pct":15.0},{"antigen":"PD-L1","expression_pct":10.0},{"antigen":"CD19","expression_pct":80.0},{"antigen":"CD20","expression_pct":12.0},{"antigen":"BCMA","expression_pct":8.0},{"antigen":"MUC1","expression_pct":16.0},{"antigen":"CEA","expression_pct":5.0}]}' "$STAGING_PATIENT_ID")
curl --fail --silent --show-error -X POST http://127.0.0.1:8000/api/v1/patients/ \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "$PATIENT_PAYLOAD" >/tmp/cellforge-patient.json
PLAN_PAYLOAD=$(printf '{"patient_id":"%s","car_version":"CARv2"}' "$STAGING_PATIENT_ID")
curl --fail --silent --show-error -X POST http://127.0.0.1:8000/api/v1/therapy/plan \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "$PLAN_PAYLOAD" >/tmp/cellforge-plan.json

python - <<'PY'
import json
with open('/tmp/cellforge-ready.json', encoding='utf-8') as f:
    ready = json.load(f)
assert ready['status'] == 'healthy', ready
assert ready['services']['response_model'] == 'research_only', ready
with open('/tmp/cellforge-plan.json', encoding='utf-8') as f:
    plan = json.load(f)
sim = plan['simulation']
assert sim['inference_source'] == 'ml_model_research_only', sim
assert sim['research_only'] is True and sim['clinical_use_allowed'] is False, sim
assert sim['treatment_decision_support_allowed'] is False, sim
assert sim['clinical_narrative'] is None, sim
assert plan['design']['research_only'] is True and plan['design']['clinical_use_allowed'] is False, plan
assert plan['protocol']['research_only'] is True and plan['protocol']['clinical_use_allowed'] is False, plan
assert plan['research_only'] is True and plan['treatment_decision_support_allowed'] is False, plan
assert sim['explanation']['model_version'] == 'v2', sim
assert 0.0 <= sim['response_probability'] <= 1.0, sim
assert plan['protocol']['steps'], plan
print('STAGING E2E PASS: PostgreSQL + S3-backed research API + v2 research-only model; clinical use blocked')
PY

"${COMPOSE[@]}" exec -T -e "STAGING_PATIENT_ID=${STAGING_PATIENT_ID}" api python - <<'PY'
import os
import boto3
from botocore.client import Config

client = boto3.client(
    "s3",
    endpoint_url=os.environ["S3_ENDPOINT"],
    aws_access_key_id=os.environ["S3_ACCESS_KEY"],
    aws_secret_access_key=os.environ["S3_SECRET_KEY"],
    region_name=os.environ.get("S3_REGION", "us-east-1"),
    config=Config(signature_version="s3v4"),
)
bucket = os.environ.get("S3_BUCKET", "barekat-cell-therapy")
keys = {item["Key"] for item in client.list_objects_v2(Bucket=bucket).get("Contents", [])}
expected = [
    f"profiles/{os.environ['STAGING_PATIENT_ID']}.json",
    "car-designs/",
    "simulations/",
    f"protocols/{os.environ['STAGING_PATIENT_ID']}/",
]
missing = [prefix for prefix in expected if not any(key.startswith(prefix) for key in keys)]
assert not missing, {"missing_object_prefixes": missing, "observed_keys": sorted(keys)}
print("S3 OBJECT ROUND-TRIP PASS:", sorted(keys))
PY

"${COMPOSE[@]}" exec -T worker celery -A barekat_cell_therapy.tasks.celery_app inspect ping --timeout=10
bash scripts/operational_recovery_check.sh
bash scripts/backup_restore_smoke_test.sh
"${COMPOSE[@]}" ps

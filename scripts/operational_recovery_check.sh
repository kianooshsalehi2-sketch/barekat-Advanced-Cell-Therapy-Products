#!/usr/bin/env bash
set -euo pipefail

: "${COMPOSE_PROJECT_NAME:?COMPOSE_PROJECT_NAME must be exported by the isolated staging runner}"
COMPOSE=(docker compose --project-name "$COMPOSE_PROJECT_NAME" -f docker-compose.yml -f docker-compose.staging.yml)
BASE_URL="${CELLFORGE_BASE_URL:-http://127.0.0.1:8000}"

# Refuse to restart anything unless the API explicitly identifies itself as
# the disposable staging stack with S3-compatible storage configured.
"${COMPOSE[@]}" exec -T api python - <<'PY'
from barekat_cell_therapy.core.config import get_settings

settings = get_settings()
if settings.app_env != "staging":
    raise SystemExit("Operational recovery check is restricted to APP_ENV=staging")
if settings.storage_backend != "s3":
    raise SystemExit("Operational recovery check requires the staging S3-compatible backend")
print("OPERATIONAL RECOVERY ENVIRONMENT GUARD PASS")
PY

wait_ready() {
  local label="$1"
  for _ in $(seq 1 60); do
    if curl --fail --silent --show-error "$BASE_URL/api/v1/health/ready" >/tmp/cellforge-operational-ready.json 2>/dev/null; then
      python - <<'PY'
import json
with open('/tmp/cellforge-operational-ready.json', encoding='utf-8') as f:
    payload = json.load(f)
assert payload.get('status') == 'healthy', payload
assert payload.get('services', {}).get('database') == 'healthy', payload
print('Readiness response validated')
PY
      echo "OPERATIONAL RECOVERY PASS: $label"
      return 0
    fi
    sleep 2
  done
  echo "Readiness did not recover after: $label" >&2
  "${COMPOSE[@]}" ps --all >&2 || true
  "${COMPOSE[@]}" logs --no-color api postgres redis worker minio >&2 || true
  return 1
}

wait_redis() {
  local label="$1"
  for _ in $(seq 1 30); do
    if "${COMPOSE[@]}" exec -T redis sh -lc 'redis-cli -a "$REDIS_PASSWORD" ping 2>/dev/null | grep -q PONG'; then
      echo "OPERATIONAL RECOVERY PASS: $label"
      return 0
    fi
    sleep 2
  done
  echo "Redis did not recover after: $label" >&2
  "${COMPOSE[@]}" logs --no-color redis >&2 || true
  return 1
}

wait_celery() {
  local label="$1"
  local output=""
  for _ in $(seq 1 30); do
    output="$("${COMPOSE[@]}" exec -T worker celery -A barekat_cell_therapy.tasks.celery_app inspect ping --timeout=5 2>&1 || true)"
    if grep -qiE 'pong|: OK' <<< "$output"; then
      echo "OPERATIONAL RECOVERY PASS: $label"
      return 0
    fi
    sleep 2
  done
  printf '%s\\n' "$output" >&2
  "${COMPOSE[@]}" logs --no-color worker >&2 || true
  echo "Celery did not recover after: $label" >&2
  return 1
}

wait_s3_health() {
  local label="$1"
  for _ in $(seq 1 60); do
    if curl --fail --silent "http://127.0.0.1:9000/minio/health/live" >/dev/null; then
      echo "OPERATIONAL RECOVERY PASS: $label"
      return 0
    fi
    sleep 2
  done
  echo "S3-compatible storage did not recover after: $label" >&2
  "${COMPOSE[@]}" logs --no-color minio storage-init >&2 || true
  return 1
}

echo "Testing API container restart recovery..."
"${COMPOSE[@]}" restart api
wait_ready "API restart"

echo "Testing PostgreSQL restart and API dependency recovery..."
"${COMPOSE[@]}" restart postgres
wait_ready "PostgreSQL restart"

echo "Testing Redis restart and Celery broker/backend recovery..."
"${COMPOSE[@]}" restart redis
wait_redis "Redis restart"
wait_ready "API after Redis restart"
wait_celery "Celery after Redis restart"

echo "Testing S3-compatible storage restart and health recovery..."
"${COMPOSE[@]}" restart minio
wait_s3_health "MinIO restart"
wait_ready "API after MinIO restart"

echo "Testing worker restart and Celery control-plane recovery..."
"${COMPOSE[@]}" restart worker
wait_celery "worker restart"

"${COMPOSE[@]}" ps --all
echo "OPERATIONAL RECOVERY PASS: API, PostgreSQL, Redis, MinIO and Celery worker lifecycle"

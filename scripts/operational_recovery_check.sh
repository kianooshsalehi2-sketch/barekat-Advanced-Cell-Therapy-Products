#!/usr/bin/env bash
set -euo pipefail

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.staging.yml)
BASE_URL="${CELLFORGE_BASE_URL:-http://127.0.0.1:8000}"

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
  "${COMPOSE[@]}" ps >&2 || true
  "${COMPOSE[@]}" logs --no-color api postgres worker >&2 || true
  return 1
}

echo "Testing API container restart recovery..."
"${COMPOSE[@]}" restart api
wait_ready "API restart"

echo "Testing PostgreSQL restart and API dependency recovery..."
"${COMPOSE[@]}" restart postgres
wait_ready "PostgreSQL restart"

echo "Testing worker restart and Celery control-plane recovery..."
"${COMPOSE[@]}" restart worker
for _ in $(seq 1 30); do
  if "${COMPOSE[@]}" exec -T worker celery -A barekat_cell_therapy.tasks.celery_app inspect ping --timeout=5 2>/dev/null | grep -qi pong; then
    echo "OPERATIONAL RECOVERY PASS: worker restart"
    exit 0
  fi
  sleep 2
done
"${COMPOSE[@]}" logs --no-color worker >&2 || true
echo "Celery worker did not recover after restart" >&2
exit 1

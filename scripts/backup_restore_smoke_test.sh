#!/usr/bin/env bash
set -euo pipefail

: "${COMPOSE_PROJECT_NAME:?COMPOSE_PROJECT_NAME must be exported by the isolated staging runner}"
COMPOSE=(docker compose --project-name "$COMPOSE_PROJECT_NAME" -f docker-compose.yml -f docker-compose.staging.yml)
: "${POSTGRES_USER:?POSTGRES_USER must be exported by the isolated staging runner}"
: "${POSTGRES_DB:?POSTGRES_DB must be exported by the isolated staging runner}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be exported by the isolated staging runner}"

RESTORE_DB="cellforge_restore_${BASHPID}"
BACKUP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/cellforge-backup-restore.XXXXXX")"
BACKUP_FILE="$BACKUP_DIR/postgres.dump"

cleanup() {
  "${COMPOSE[@]}" exec -T postgres dropdb --if-exists -U "$POSTGRES_USER" "$RESTORE_DB" >/dev/null 2>&1 || true
  rm -rf -- "$BACKUP_DIR"
}
trap cleanup EXIT

# This check is intentionally restricted to the disposable staging stack.
"${COMPOSE[@]}" exec -T api python - <<'PY'
from barekat_cell_therapy.core.config import get_settings
settings = get_settings()
if settings.app_env != "staging":
    raise SystemExit("Backup/restore smoke test is restricted to APP_ENV=staging")
if settings.storage_backend != "s3":
    raise SystemExit("Backup/restore smoke test requires the staging S3-compatible backend")
print("BACKUP/RESTORE ENVIRONMENT GUARD PASS")
PY

echo "Creating PostgreSQL custom-format backup..."
"${COMPOSE[@]}" exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom > "$BACKUP_FILE"
test -s "$BACKUP_FILE"
BACKUP_BYTES="$(wc -c < "$BACKUP_FILE" | tr -d ' ')"
BACKUP_SHA256="$(sha256sum "$BACKUP_FILE" | awk '{print $1}')"
echo "POSTGRES BACKUP ARTIFACT: size_bytes=$BACKUP_BYTES sha256=$BACKUP_SHA256"

echo "Restoring PostgreSQL backup into an isolated temporary database..."
"${COMPOSE[@]}" exec -T postgres createdb -U "$POSTGRES_USER" "$RESTORE_DB"
cat "$BACKUP_FILE" | "${COMPOSE[@]}" exec -T postgres pg_restore \
  -U "$POSTGRES_USER" --dbname="$RESTORE_DB" --no-owner --no-acl --exit-on-error

fingerprint_table() {
  local database="$1"
  local table="$2"
  local order_column="$3"
  local row_count
  local checksum

  row_count="$("${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$database" -Atqc "SELECT count(*) FROM ${table}")"
  checksum="$("${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$database" -Atqc "SELECT row_to_json(t)::text FROM ${table} t ORDER BY ${order_column}" | sha256sum | awk '{print $1}')"
  printf '%s=%s:%s\n' "$table" "$row_count" "$checksum"
}

count_core_rows() {
  local database="$1"
  fingerprint_table "$database" patients patient_id
  fingerprint_table "$database" car_designs design_id
  fingerprint_table "$database" simulations simulation_id
  fingerprint_table "$database" production_protocols protocol_id
  fingerprint_table "$database" batch_jobs job_id
}

SOURCE_COUNTS="$(count_core_rows "$POSTGRES_DB")"
RESTORED_COUNTS="$(count_core_rows "$RESTORE_DB")"
if [[ "$SOURCE_COUNTS" != "$RESTORED_COUNTS" ]]; then
  printf 'Source counts:\n%s\nRestored counts:\n%s\n' "$SOURCE_COUNTS" "$RESTORED_COUNTS" >&2
  echo "POSTGRES BACKUP/RESTORE FAILED: table counts differ" >&2
  exit 1
fi
echo "POSTGRES BACKUP/RESTORE PASS"
printf '%s\n' "$RESTORED_COUNTS"

echo "Verifying S3-compatible storage write/read/delete using synthetic bytes only..."
"${COMPOSE[@]}" exec -T api python - <<'PY'
import json
import os
import uuid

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
bucket = os.environ["S3_BUCKET"]
key = f"profiles/RECOVERY_SMOKE_{uuid.uuid4().hex}.json"
payload = json.dumps(
    {"kind": "synthetic_recovery_probe", "random_id": uuid.uuid4().hex},
    sort_keys=True,
).encode("utf-8")
try:
    client.put_object(Bucket=bucket, Key=key, Body=payload, ContentType="application/json")
    restored = client.get_object(Bucket=bucket, Key=key)["Body"].read()
    if restored != payload:
        raise SystemExit("S3 recovery probe payload did not round-trip exactly")
    print("S3-COMPATIBLE SYNTHETIC OBJECT ROUND-TRIP PASS")
finally:
    client.delete_object(Bucket=bucket, Key=key)
PY

echo "BACKUP/RESTORE SMOKE PASS: PostgreSQL dump/restore and S3 synthetic-object round-trip"

"""One-way conversion of legacy plaintext PHI to AWS KMS envelope ciphertext.

Preconditions:
  1. Stop all application and worker writers.
  2. Take and verify restorable database and object-store backups.
  3. Apply Alembic revision 003.
  4. Set PHI_ENCRYPTION_ENABLED=true and configure a customer-managed KMS key.
  5. Grant the migration identity kms:GenerateDataKey and kms:DescribeKey plus
     kms:GetKeyRotationStatus; the application needs kms:Decrypt at runtime.

The operation is idempotent. It never writes decrypted plaintext to disk.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import boto3
from sqlalchemy import inspect, text

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import engine
from barekat_cell_therapy.core.phi_encryption import (
    ENVELOPE_PREFIX,
    PHI_DB_FIELDS,
    get_phi_cipher,
)


def _typed_value(raw: object, kind: str) -> object:
    value = str(raw)
    if kind in {"str", "json"}:
        return value
    if kind == "float":
        return float(value)
    if kind == "int":
        return int(value)
    if kind == "bool":
        lowered = value.strip().lower()
        if lowered in {"true", "1", "t", "yes"}:
            return True
        if lowered in {"false", "0", "f", "no"}:
            return False
        raise ValueError(f"Unsupported boolean in existing PHI column: {value!r}")
    raise ValueError(f"Unsupported PHI field type: {kind}")


def migrate_database() -> int:
    cipher = get_phi_cipher()
    count = 0
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table, fields in PHI_DB_FIELDS.items():
            if not inspector.has_table(table):
                raise RuntimeError(f"Required PHI table not found: {table}")
            columns = {item["name"] for item in inspector.get_columns(table)}
            if "id" not in columns:
                raise RuntimeError(f"Primary key id missing from PHI table: {table}")
            for column, kind in fields.items():
                if column not in columns:
                    raise RuntimeError(f"Required PHI field not found: {table}.{column}")
                rows = connection.execute(
                    text(
                        f'SELECT id, "{column}" FROM "{table}" '
                        f'WHERE "{column}" IS NOT NULL'
                    )
                ).all()
                for row_id, raw in rows:
                    raw_text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
                    if raw_text.startswith(ENVELOPE_PREFIX):
                        continue
                    typed = _typed_value(raw, kind)
                    encrypted = cipher.encrypt_value(typed, f"{table}.{column}")
                    connection.execute(
                        text(f'UPDATE "{table}" SET "{column}" = :value WHERE id = :id'),
                        {"value": encrypted, "id": row_id},
                    )
                    count += 1
    return count


def migrate_local_storage() -> int:
    settings = get_settings()
    root = Path(settings.local_storage_dir).resolve()
    if not root.exists():
        return 0
    cipher = get_phi_cipher()
    count = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root).as_posix()
        payload = path.read_bytes()
        if payload.startswith(ENVELOPE_PREFIX.encode("ascii")):
            continue
        encrypted = cipher.encrypt_bytes(payload, f"storage:{relative}").encode("ascii")
        temporary = path.with_suffix(path.suffix + ".phi-migrating")
        temporary.write_bytes(encrypted)
        temporary.replace(path)
        count += 1
    return count


def migrate_s3_storage() -> int:
    settings = get_settings()
    if settings.storage_backend != "s3":
        return 0
    cipher = get_phi_cipher()
    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key or None,
        aws_secret_access_key=settings.s3_secret_key or None,
        region_name=settings.s3_region,
    )
    count = 0
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=settings.s3_bucket):
        for item in page.get("Contents", []):
            key = item["Key"]
            response = client.get_object(Bucket=settings.s3_bucket, Key=key)
            payload = response["Body"].read()
            if payload.startswith(ENVELOPE_PREFIX.encode("ascii")):
                continue
            encrypted = cipher.encrypt_bytes(payload, f"storage:{key}").encode("ascii")
            client.put_object(
                Bucket=settings.s3_bucket,
                Key=key,
                Body=encrypted,
                ContentType=response.get("ContentType", "application/octet-stream"),
                Metadata={**response.get("Metadata", {}), "cellforge-phi-encrypted": "v1"},
            )
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-backup", action="store_true", help="Confirm verified backups exist")
    args = parser.parse_args()
    settings = get_settings()
    if not args.confirm_backup:
        raise SystemExit("Refusing migration: pass --confirm-backup only after testing database and object-store restore")
    if not settings.phi_encryption_enabled or not settings.phi_kms_key_id or not settings.phi_kms_region:
        raise SystemExit("Set PHI_ENCRYPTION_ENABLED=true, PHI_KMS_KEY_ID and PHI_KMS_REGION first")
    key_status = get_phi_cipher().verify_managed_key()
    print(json.dumps({"kms_key_id": key_status["key_id"], "rotation": key_status["rotation_enabled"]}))
    db_rows = migrate_database()
    local_objects = migrate_local_storage()
    s3_objects = migrate_s3_storage()
    print(json.dumps({"encrypted_db_values": db_rows, "encrypted_local_objects": local_objects, "encrypted_s3_objects": s3_objects}))


if __name__ == "__main__":
    main()

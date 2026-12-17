"""Re-wrap CellForge data-encryption keys under the currently configured AWS KMS key.

This does not decrypt PHI in the application and is used for a KMS key replacement,
not routine automatic key-material rotation. Take and verify backups first.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import boto3
from sqlalchemy import text

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import engine
from barekat_cell_therapy.core.phi_encryption import ENVELOPE_PREFIX, PHI_DB_FIELDS, get_phi_cipher


def rewrap_database() -> int:
    cipher = get_phi_cipher()
    count = 0
    with engine.begin() as connection:
        for table, fields in PHI_DB_FIELDS.items():
            for column in fields:
                rows = connection.execute(
                    text(f'SELECT id, "{column}" FROM "{table}" WHERE "{column}" LIKE :prefix'),
                    {"prefix": ENVELOPE_PREFIX + "%"},
                ).all()
                for row_id, envelope in rows:
                    updated = cipher.rewrap_envelope(str(envelope), f"{table}.{column}")
                    connection.execute(
                        text(f'UPDATE "{table}" SET "{column}"=:value WHERE id=:id'),
                        {"value": updated, "id": row_id},
                    )
                    count += 1
    return count


def rewrap_local_storage() -> int:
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
        current = path.read_bytes()
        if not current.startswith(ENVELOPE_PREFIX.encode("ascii")):
            raise RuntimeError(f"Plaintext object found during rewrap: {path.name}")
        updated = cipher.rewrap_envelope(current.decode("ascii"), f"storage:{relative}").encode("ascii")
        temporary = path.with_suffix(path.suffix + ".rewrapping")
        temporary.write_bytes(updated)
        temporary.replace(path)
        count += 1
    return count


def rewrap_s3_storage() -> int:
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
            current = response["Body"].read()
            if not current.startswith(ENVELOPE_PREFIX.encode("ascii")):
                raise RuntimeError("Plaintext object found in S3 during KMS rewrap")
            updated = cipher.rewrap_envelope(current.decode("ascii"), f"storage:{key}").encode("ascii")
            client.put_object(
                Bucket=settings.s3_bucket,
                Key=key,
                Body=updated,
                ContentType=response.get("ContentType", "application/octet-stream"),
                Metadata={**response.get("Metadata", {}), "cellforge-phi-encrypted": "v1"},
            )
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-backup", action="store_true", help="Confirm verified backups exist")
    args = parser.parse_args()
    if not args.confirm_backup:
        raise SystemExit("Refusing KMS rewrap: pass --confirm-backup only after testing restore")
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise SystemExit("PHI_ENCRYPTION_ENABLED must be true")
    key_status = get_phi_cipher().verify_managed_key()
    db = rewrap_database()
    local = rewrap_local_storage()
    s3 = rewrap_s3_storage()
    print(json.dumps({"destination_key_id": key_status["key_id"], "db_values_rewrapped": db, "local_objects_rewrapped": local, "s3_objects_rewrapped": s3}))


if __name__ == "__main__":
    main()

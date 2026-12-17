#!/usr/bin/env python3
"""Encrypt and verify existing patient-bearing JSON objects in CellForge storage.

Run only after Alembic revision 007 has encrypted database fields. Use an approved
backup first. Production keys are retrieved from AWS Secrets Manager; this script
never accepts or writes a production key on the command line.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

from barekat_cell_therapy.core.database import engine
from barekat_cell_therapy.core.phi import decrypt_value, encrypt_value, get_phi_keyring
from barekat_cell_therapy.core.storage import StorageService

PHI_OBJECT_SEGMENTS = {"profiles", "car-designs", "protocols", "simulations"}


def _is_phi_object(key: str) -> bool:
    parts = key.split("/")
    return any(part in PHI_OBJECT_SEGMENTS for part in parts)


def iter_phi_object_keys(storage: StorageService) -> list[str]:
    """Discover only patient-bearing JSON object families; do not dump object data."""
    if storage.local_only:
        root = storage.local_dir.resolve()
        if not root.exists():
            return []
        keys = []
        for path in root.rglob("*.json"):
            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                raise ValueError("Object-store symlink escapes the configured storage root")
            key = path.relative_to(root).as_posix()
            if _is_phi_object(key):
                keys.append(key)
        return sorted(set(keys))

    if storage.client is None:
        raise RuntimeError("Object storage client is unavailable")
    paginator = storage.client.get_paginator("list_objects_v2")
    keys: list[str] = []
    for page in paginator.paginate(Bucket=storage.bucket):
        for item in page.get("Contents", []):
            key = item.get("Key")
            if isinstance(key, str) and _is_phi_object(key) and key.endswith(".json"):
                keys.append(key)
    return sorted(set(keys))


def migrate_one_object(storage: StorageService, object_key: str) -> dict[str, Any]:
    """Encrypt or verify one object, then read it back and compare the payload."""
    safe_key = storage._validate_object_key(object_key)
    context = f"object:{storage.bucket}:{safe_key}"
    original = storage.download_bytes(safe_key)
    try:
        text_value = original.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Patient object is not UTF-8 JSON: {safe_key}") from exc

    if text_value.startswith("CFPHI1:"):
        plain = decrypt_value(text_value, context)
        status = "already_encrypted_verified"
    else:
        # Only known patient-bearing JSON objects are eligible; do not encrypt arbitrary bytes.
        json.loads(text_value)
        plain = text_value
        encrypted = encrypt_value(plain, context).encode("utf-8")
        storage.upload_bytes(
            encrypted,
            safe_key,
            content_type="application/vnd.cellforge.phi-envelope",
        )
        status = "encrypted_and_readback_verified"

    readback = storage.download_bytes(safe_key).decode("utf-8")
    recovered = decrypt_value(readback, context)
    # Canonical JSON comparison avoids formatting-only differences.
    expected = json.dumps(json.loads(plain), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    actual = json.dumps(json.loads(recovered), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if expected != actual:
        raise ValueError(f"PHI object read-back verification failed: {safe_key}")

    return {
        "status": status,
        "ciphertext_sha256": hashlib.sha256(readback.encode("utf-8")).hexdigest(),
        "plaintext_sha256": hashlib.sha256(plain.encode("utf-8")).hexdigest(),
    }


def migrate_objects(storage: StorageService, object_keys: list[str]) -> dict[str, Any]:
    """Migrate an explicit discovered key set and return only aggregate verification data."""
    results = [migrate_one_object(storage, key) for key in object_keys]
    counts: dict[str, int] = {}
    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    return {
        "status": "PASS",
        "object_count": len(results),
        "status_counts": counts,
        "all_objects_authenticated_and_readback_verified": True,
        "clinical_use": False,
        "object_keys_returned": False,
    }


def mark_object_migration_verified(
    object_count: int,
    *,
    database_engine=engine,
    active_key_id: str | None = None,
) -> None:
    """Set the deployment gate only after every discovered object passes read-back."""
    key_id = active_key_id or get_phi_keyring().active_key_id
    timestamp = datetime.now(timezone.utc)
    with database_engine.begin() as connection:
        result = connection.execute(
            text(
                "UPDATE phi_encryption_migration_state "
                "SET objects_verified_at = :verified_at, "
                "objects_verified_count = :object_count, active_key_id = :key_id "
                "WHERE id = 1 AND database_verified_at IS NOT NULL"
            ),
            {
                "verified_at": timestamp,
                "object_count": object_count,
                "key_id": key_id,
            },
        )
        if result.rowcount != 1:
            raise RuntimeError(
                "Database PHI migration state is missing or not verified; "
                "run Alembic revision 007 first."
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("artifacts/phi_object_migration_report.json"),
    )
    args = parser.parse_args()

    storage = StorageService()
    keys = iter_phi_object_keys(storage)
    if args.dry_run:
        report = {
            "status": "DRY_RUN",
            "candidate_object_count": len(keys),
            "object_keys_returned": False,
            "migration_state_updated": False,
            "clinical_use": False,
        }
    else:
        report = migrate_objects(storage, keys)
        mark_object_migration_verified(len(keys))
        report["migration_state_updated"] = True
        report["active_key_id"] = get_phi_keyring().active_key_id

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Re-key clinical object-store names to opaque HMAC-SHA256 paths.

Default mode is read-only. With --apply, each old object is decrypted and authenticated,
copied to its new HMAC path, read back and verified, then the database pointer and audit
event are committed in one transaction. Old objects are retained unless --delete-old is
explicitly supplied. Reports never contain plaintext digests or raw identifiers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from barekat_cell_therapy.core.config import get_settings  # noqa: E402
from barekat_cell_therapy.core.database import SessionLocal  # noqa: E402
from barekat_cell_therapy.core.storage import StorageService  # noqa: E402
from barekat_cell_therapy.models.patient import (  # noqa: E402
    CarDesign,
    Patient,
    ProductionProtocol,
    Simulation,
)
from barekat_cell_therapy.services.audit import write_audit  # noqa: E402


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _delete_object(storage: StorageService, object_key: str) -> None:
    if storage.local_only:
        storage._local_path(object_key).unlink(missing_ok=True)
        return
    storage.client.delete_object(Bucket=storage.bucket, Key=object_key)


def _process_model(
    db,
    storage: StorageService,
    model,
    pointer_name: str,
    target_key,
    resource_type: str,
    report: dict,
    limit: int | None,
    apply: bool,
    delete_old: bool,
) -> None:
    last_id = 0
    while True:
        if limit is not None and report["objects_seen"] >= limit:
            return
        rows = (
            db.query(model)
            .filter(
                model.id > last_id,
                getattr(model, pointer_name).isnot(None),
            )
            .order_by(model.id.asc())
            .limit(100)
            .all()
        )
        if not rows:
            return

        for row in rows:
            last_id = row.id
            if limit is not None and report["objects_seen"] >= limit:
                return

            old_key = getattr(row, pointer_name)
            new_key = target_key(row)
            report["objects_seen"] += 1
            old_hash = _fingerprint(old_key)
            new_hash = _fingerprint(new_key)

            if old_key == new_key:
                report["already_opaque"] += 1
                continue

            phase = "read_existing_object"
            try:
                plaintext = storage.download_bytes(old_key)
                plaintext_hash = hashlib.sha256(plaintext).hexdigest()
                if not apply:
                    report["would_rekey"] += 1
                    report["items"].append({
                        "resource_type": resource_type,
                        "old_key_sha256": old_hash,
                        "new_key_sha256": new_hash,
                        "status": "WOULD_REKEY",
                    })
                    continue

                phase = "write_opaque_object"
                storage.upload_bytes(plaintext, new_key, content_type="application/json")
                phase = "verify_opaque_object"
                readback = storage.download_bytes(new_key)
                if hashlib.sha256(readback).hexdigest() != plaintext_hash:
                    raise RuntimeError("Opaque-key object failed authenticated read-back")

                phase = "commit_database_pointer_and_audit"
                setattr(row, pointer_name, new_key)
                write_audit(
                    db,
                    action="storage.object_rekey",
                    resource_type=resource_type,
                    resource_id=old_hash[:24],
                    actor_id=None,
                    detail={
                        "old_key_sha256": old_hash,
                        "new_key_sha256": new_hash,
                    },
                )
                db.commit()
                report["rekeyed"] += 1
                phase = "delete_old_object"

                old_deleted = False
                delete_error = None
                if delete_old:
                    try:
                        _delete_object(storage, old_key)
                        old_deleted = True
                        report["old_objects_deleted"] += 1
                    except Exception as exc:
                        delete_error = type(exc).__name__
                        report["delete_failures"] += 1

                report["items"].append({
                    "resource_type": resource_type,
                    "old_key_sha256": old_hash,
                    "new_key_sha256": new_hash,
                    "status": "REKEYED",
                    "old_object_deleted": old_deleted,
                    "delete_error_type": delete_error,
                })
            except Exception as exc:
                db.rollback()
                report["failures"] += 1
                report["items"].append({
                    "resource_type": resource_type,
                    "old_key_sha256": old_hash,
                    "new_key_sha256": new_hash,
                    "status": "FAILED",
                    "error_type": type(exc).__name__,
                    "failure_stage": phase,
                })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Copy objects and update database pointers")
    parser.add_argument(
        "--delete-old",
        action="store_true",
        help="Delete old ID-bearing objects only after new object read-back and pointer commit",
    )
    parser.add_argument("--limit", type=int, default=None, help="Limit a canary run to N records")
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/reports/opaque-object-key-migration.json"),
    )
    args = parser.parse_args()

    if args.delete_old and not args.apply:
        parser.error("--delete-old requires --apply")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")

    settings = get_settings()
    if not settings.phi_encryption_enabled:
        parser.error("Enable PHI_ENCRYPTION_ENABLED before migrating clinical objects")
    if len(settings.storage_key_hmac_secret) < 32:
        parser.error("STORAGE_KEY_HMAC_SECRET must contain at least 32 characters")
    if settings.storage_backend != "s3":
        parser.error("This migration currently supports S3-compatible storage only")

    storage = StorageService()
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "apply" if args.apply else "dry-run",
        "objects_seen": 0,
        "would_rekey": 0,
        "rekeyed": 0,
        "already_opaque": 0,
        "old_objects_deleted": 0,
        "failures": 0,
        "delete_failures": 0,
        "items": [],
    }

    with SessionLocal() as db:
        _process_model(
            db, storage, Patient, "profile_object_key",
            lambda row: storage.profile_key(row.patient_id),
            "patient_profile", report, args.limit, args.apply, args.delete_old,
        )
        _process_model(
            db, storage, CarDesign, "design_object_key",
            lambda row: storage.car_design_key(row.design_id),
            "car_design", report, args.limit, args.apply, args.delete_old,
        )
        _process_model(
            db, storage, Simulation, "result_object_key",
            lambda row: storage.simulation_key(row.simulation_id),
            "simulation_result", report, args.limit, args.apply, args.delete_old,
        )
        _process_model(
            db, storage, ProductionProtocol, "protocol_object_key",
            lambda row: storage.protocol_key(row.patient_id, row.design_id, row.protocol_id),
            "production_protocol", report, args.limit, args.apply, args.delete_old,
        )

    report["failure_stages"] = {}
    report["failure_types"] = {}
    for item in report["items"]:
        if item.get("status") == "FAILED":
            stage = item.get("failure_stage", "unknown")
            error_type = item.get("error_type", "unknown")
            report["failure_stages"][stage] = report["failure_stages"].get(stage, 0) + 1
            report["failure_types"][error_type] = report["failure_types"].get(error_type, 0) + 1
    report["complete"] = report["failures"] == 0 and report["delete_failures"] == 0
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "items"}, indent=2))
    print(f"Detailed privacy-safe report: {args.report}")
    return 1 if not report["complete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

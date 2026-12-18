#!/usr/bin/env python3
"""Rewrap encrypted PHI database fields and objects using the configured provider.

For static-key rotation, supply historical and new keys in PHI_ENCRYPTION_KEYS_JSON
and choose the new PHI_ENCRYPTION_ACTIVE_KEY_ID. For a static-to-KMS migration,
configure PHI_ENCRYPTION_PROVIDER=aws_kms and temporarily supply old static keys
in PHI_ENCRYPTION_LEGACY_KEYS_JSON. This tool always defaults to a read-only dry-run.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import select, update

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import SessionLocal
from barekat_cell_therapy.models.patient import BatchJob, CarDesign, Patient, ProductionProtocol, Simulation
from migrate_phi_storage_objects import migrate_local, migrate_s3


DB_FIELDS = {
    Patient: ("hla_profile_json", "antigen_expression_json", "best_target_antigen"),
    CarDesign: ("target_antigen", "scfv_affinity", "costimulatory_domains", "design_json"),
    Simulation: (
        "response_probability",
        "predicted_response",
        "crs_grade",
        "neurotoxicity_risk",
        "efficacy_score",
        "safety_score",
        "longitudinal_json",
        "explanation_json",
    ),
    ProductionProtocol: (
        "vector_type",
        "transduction_efficiency",
        "target_cell_dose",
        "protocol_json",
    ),
    BatchJob: ("results_json", "patient_ids_json"),
}


def rotate_database(apply: bool) -> int:
    settings = get_settings()
    processed = 0
    with SessionLocal() as session:
        for model, fields in DB_FIELDS.items():
            statement = select(model.id, *(getattr(model, field) for field in fields))
            for row in session.execute(statement):
                row_id = row[0]
                values = {
                    field: row[index + 1]
                    for index, field in enumerate(fields)
                    if row[index + 1] is not None
                }
                if not values:
                    continue
                processed += len(values)
                if apply:
                    session.execute(
                        update(model).where(model.id == row_id).values(**values)
                    )
            if apply:
                session.commit()
    print(
        json.dumps(
            {
                "database_fields_processed": processed,
                "mode": "apply" if apply else "dry-run",
                "encryption_provider": getattr(settings, "phi_encryption_provider", "static"),
                "active_key_id": (
                    settings.phi_kms_key_id
                    if getattr(settings, "phi_encryption_provider", "static") == "aws_kms"
                    else settings.phi_encryption_active_key_id
                ),
            },
            sort_keys=True,
        )
    )
    return processed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="rewrite ciphertext using the active key")
    parser.add_argument(
        "--confirm-recoverable-backup",
        action="store_true",
        help="confirm a recoverable database/object snapshot or bucket versioning exists",
    )
    parser.add_argument("--local-root", help="rotate local JSON objects instead of S3 objects")
    args = parser.parse_args()

    if args.apply and not args.confirm_recoverable_backup:
        raise SystemExit("--apply requires --confirm-recoverable-backup after verifying a recoverable snapshot")
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise SystemExit("PHI_ENCRYPTION_ENABLED and a valid encryption provider are required")

    from barekat_cell_therapy.core.encryption import validate_encryption_configuration

    validate_encryption_configuration()
    provider = getattr(settings, "phi_encryption_provider", "static")
    if provider == "aws_kms":
        if not settings.phi_kms_key_id or not settings.phi_kms_region:
            raise SystemExit("AWS KMS provider requires PHI_KMS_KEY_ID and PHI_KMS_REGION")
        if settings.phi_encryption_legacy_keys_json:
            print(
                "KMS migration mode: legacy static envelopes can be read and rewritten; "
                "retain the legacy keyring until backups and stored objects are verified."
            )
    else:
        keyring = json.loads(settings.phi_encryption_keys_json or "{}")
        if len(keyring) < 2:
            print(
                "Warning: static keyring contains fewer than two keys; confirm that old ciphertexts "
                "are still readable before applying rotation."
            )
    if args.apply:
        print("APPLY mode: encrypted data will be rewritten in place.")
    else:
        print("DRY-RUN mode: no data will be changed.")

    database_fields = rotate_database(args.apply)
    if args.local_root:
        plaintext, encrypted, skipped = migrate_local(
            Path(args.local_root),
            settings.s3_bucket,
            args.apply,
        )
    else:
        plaintext, encrypted, skipped = migrate_s3(settings.s3_bucket, args.apply)

    print(
        json.dumps(
            {
                "database_fields_processed": database_fields,
                "object_plaintext_seen": plaintext,
                "object_encrypted_seen": encrypted,
                "object_mode": "apply" if args.apply else "dry-run",
                "skipped_non_cellforge_objects": skipped,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()

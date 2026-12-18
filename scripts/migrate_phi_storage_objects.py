#!/usr/bin/env python3
"""Encrypt existing S3/local JSON records before enabling PHI encryption.

Default mode is a read-only audit. Use --apply only after taking a recoverable storage
snapshot and ensuring the current keyring is injected from the deployment secret manager.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

import boto3
from botocore.client import Config

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.encryption import decrypt_text, encrypt_text, is_encrypted


def _context(bucket: str, object_key: str) -> str:
    return f"s3-json:{bucket}:{object_key}"


def _is_supported_object_key(object_key: str) -> bool:
    """Only migrate JSON objects written by CellForge domain storage services."""
    allowed_prefixes = ("profiles/", "car-designs/", "simulations/", "protocols/")
    return object_key.endswith(".json") and object_key.startswith(allowed_prefixes)


def _rewrite_bytes(raw: bytes, bucket: str, object_key: str, apply: bool) -> tuple[bytes, str]:
    text_value = raw.decode("utf-8")
    context = _context(bucket, object_key)
    if is_encrypted(text_value):
        plaintext = decrypt_text(text_value, context)
        json.loads(plaintext)
        envelope = encrypt_text(plaintext, context) if apply else text_value
        return envelope.encode("utf-8"), "encrypted"
    json.loads(text_value)  # Fail on corrupt/non-JSON payloads; do not overwrite them.
    envelope = encrypt_text(text_value, context) if apply else text_value
    return envelope.encode("utf-8"), "plaintext"


def migrate_local(root: Path, bucket: str, apply: bool) -> tuple[int, int, int]:
    plain_count = encrypted_count = skipped_count = 0
    for path in root.rglob("*.json"):
        if not path.is_file() or path.is_symlink():
            skipped_count += 1
            continue
        relative_key = path.relative_to(root).as_posix()
        if not _is_supported_object_key(relative_key):
            skipped_count += 1
            continue
        raw = path.read_bytes()
        rewritten, state = _rewrite_bytes(raw, bucket, relative_key, apply)
        if state == "encrypted":
            encrypted_count += 1
        else:
            plain_count += 1
        if apply and rewritten != raw:
            fd, temp_name = tempfile.mkstemp(prefix=".phi-migrate-", dir=path.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(rewritten)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp_name, path)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
    return plain_count, encrypted_count, skipped_count


def migrate_s3(bucket: str, apply: bool) -> tuple[int, int, int]:
    settings = get_settings()
    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(signature_version="s3v4"),
    )
    plain_count = encrypted_count = skipped_count = 0
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for item in page.get("Contents", []):
            key = item["Key"]
            if not _is_supported_object_key(key):
                skipped_count += 1
                continue
            response = client.get_object(Bucket=bucket, Key=key)
            raw = response["Body"].read()
            rewritten, state = _rewrite_bytes(raw, bucket, key, apply)
            if state == "encrypted":
                encrypted_count += 1
            else:
                plain_count += 1
            if apply and rewritten != raw:
                client.put_object(
                    Bucket=bucket,
                    Key=key,
                    Body=rewritten,
                    ContentType="application/octet-stream",
                    Metadata={
                        **response.get("Metadata", {}),
                        "cellforge-encryption": "AES-256-GCM",
                        "cellforge-key-id": (
                            settings.phi_kms_key_id
                            if getattr(settings, "phi_encryption_provider", "static") == "aws_kms"
                            else settings.phi_encryption_active_key_id
                        ),
                    },
                )
    return plain_count, encrypted_count, skipped_count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="rewrite plaintext objects in place")
    parser.add_argument(
        "--confirm-recoverable-backup",
        action="store_true",
        help="confirm a recoverable DB/object snapshot or bucket versioning exists",
    )
    parser.add_argument("--local-root", type=Path, help="migrate a local storage directory instead of S3")
    args = parser.parse_args()

    if args.apply and not args.confirm_recoverable_backup:
        raise SystemExit("--apply requires --confirm-recoverable-backup after verifying a recoverable snapshot")
    if args.local_root and (not args.local_root.exists() or not args.local_root.is_dir()):
        raise SystemExit("--local-root must be an existing directory")
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise SystemExit("PHI_ENCRYPTION_ENABLED must be true and a valid encryption provider must be configured")

    from barekat_cell_therapy.core.encryption import validate_encryption_configuration

    validate_encryption_configuration()
    if getattr(settings, "phi_encryption_provider", "static") == "aws_kms":
        if not settings.phi_kms_key_id or not settings.phi_kms_region:
            raise SystemExit("AWS KMS mode requires PHI_KMS_KEY_ID and PHI_KMS_REGION")
    if args.apply:
        print("APPLY mode: object contents will be rewritten in place. Confirm storage snapshot exists.")
    else:
        print("DRY-RUN mode: no data will be changed. Use --apply after taking a recoverable snapshot.")

    if args.local_root:
        plain, encrypted, skipped = migrate_local(
            args.local_root, settings.s3_bucket, args.apply
        )
    else:
        plain, encrypted, skipped = migrate_s3(settings.s3_bucket, args.apply)

    print(
        json.dumps(
            {
                "mode": "apply" if args.apply else "dry-run",
                "plaintext_objects": plain,
                "encrypted_objects_seen": encrypted,
                "total_objects": plain + encrypted,
                "skipped_non_cellforge_objects": skipped,
            },
            sort_keys=True,
        )
    )
    if plain and not args.apply:
        print("Action required: rerun with --apply after snapshot approval.")


if __name__ == "__main__":
    main()

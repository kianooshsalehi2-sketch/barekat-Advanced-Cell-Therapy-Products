"""Re-encrypt legacy PHI objects in object storage. Default mode is a dry run."""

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
from barekat_cell_therapy.core.crypto import (  # noqa: E402
    decrypt_object_bytes,
    encrypt_object_bytes,
    is_encrypted_object,
)

PREFIXES = ("profiles/", "car-designs/", "protocols/", "simulations/")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write encrypted object replacements")
    parser.add_argument("--report", type=Path, default=Path("data/reports/storage-reencryption.json"))
    args = parser.parse_args()

    settings = get_settings()
    if not settings.phi_encryption_enabled:
        parser.error("Enable PHI_ENCRYPTION_ENABLED and configure PHI_ENCRYPTION_KEYS first")
    if settings.storage_backend != "s3":
        parser.error("This migration currently supports S3-compatible object storage only")

    import boto3
    from botocore.client import Config

    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(signature_version="s3v4"),
    )
    paginator = client.get_paginator("list_objects_v2")
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "apply" if args.apply else "dry-run",
        "objects_seen": 0,
        "already_encrypted": 0,
        "objects_encrypted": 0,
        "failures": 0,
        "items": [],
    }

    for prefix in PREFIXES:
        for page in paginator.paginate(Bucket=settings.s3_bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                key = item["Key"]
                report["objects_seen"] += 1
                key_fingerprint = hashlib.sha256(key.encode("utf-8")).hexdigest()
                try:
                    response = client.get_object(Bucket=settings.s3_bucket, Key=key)
                    body = response["Body"].read()
                    source_sha256 = hashlib.sha256(body).hexdigest()
                    is_encrypted = is_encrypted_object(body, key)
                    entry_status = "WOULD_ENCRYPT"
                    if is_encrypted:
                        if settings.phi_key_provider == "aws-kms" and body.startswith(b"CFOBJ1|"):
                            body = decrypt_object_bytes(body, key)
                            entry_status = "REWRAPPED_TO_KMS"
                        else:
                            report["already_encrypted"] += 1
                            continue
                    ciphertext = encrypt_object_bytes(body, key)
                    entry = {
                        "object_key_sha256": key_fingerprint,
                        "source_bytes": len(body),
                        "source_sha256": source_sha256,
                        "plaintext_sha256": hashlib.sha256(body).hexdigest(),
                        "ciphertext_sha256": hashlib.sha256(ciphertext).hexdigest(),
                        "status": entry_status,
                    }
                    if args.apply:
                        client.put_object(
                            Bucket=settings.s3_bucket,
                            Key=key,
                            Body=ciphertext,
                            ContentType=response.get("ContentType", "application/octet-stream"),
                            Metadata={"encryption": "AES-256-GCM"},
                        )
                        entry["status"] = (
                            "REWRAPPED_TO_KMS"
                            if entry_status == "REWRAPPED_TO_KMS"
                            else "ENCRYPTED"
                        )
                        report["objects_encrypted"] += 1
                    report["items"].append(entry)
                except Exception as exc:
                    report["failures"] += 1
                    report["items"].append({
                        "object_key_sha256": key_fingerprint,
                        "status": "FAILED",
                        "error_type": type(exc).__name__,
                    })

    report["complete"] = report["failures"] == 0
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "items"}, indent=2))
    print(f"Detailed report: {args.report}")
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

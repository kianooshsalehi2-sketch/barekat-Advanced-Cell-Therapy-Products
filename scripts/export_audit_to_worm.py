#!/usr/bin/env python3
"""Export a bounded, redacted audit batch to an AWS S3 Object Lock WORM bucket.

Default mode is dry-run. Production apply requires workload identity, an
Object-Lock-enabled/versioned bucket, SSE-KMS and compliance retention.
"""
from __future__ import annotations

import argparse
import json

from sqlalchemy import select

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import SessionLocal
from barekat_cell_therapy.models.user import AuditLog
from barekat_cell_therapy.services.audit_worm import create_audit_worm_client, export_audit_batch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--after-id", type=int, default=0, help="export audit rows with id greater than this value")
    parser.add_argument("--limit", type=int, default=500, help="maximum rows in this batch (1-5000)")
    parser.add_argument("--apply", action="store_true", help="write and verify the immutable export; default is dry-run")
    args = parser.parse_args()

    if args.after_id < 0:
        raise SystemExit("--after-id must be non-negative")
    if not 1 <= args.limit <= 5000:
        raise SystemExit("--limit must be between 1 and 5000")

    settings = get_settings()
    if settings.app_env != "production":
        raise SystemExit("Audit WORM export is restricted to APP_ENV=production")
    if not settings.audit_log_enabled or not settings.audit_worm_enabled:
        raise SystemExit("AUDIT_LOG_ENABLED and AUDIT_WORM_ENABLED must be true")
    if not settings.s3_use_iam_role:
        raise SystemExit("S3_USE_IAM_ROLE must be true; static AWS credentials are not accepted")

    statement = (
        select(AuditLog)
        .where(AuditLog.id > args.after_id)
        .order_by(AuditLog.id.asc())
        .limit(args.limit)
    )
    with SessionLocal() as session:
        rows = list(session.execute(statement).scalars())
        client = create_audit_worm_client(settings.audit_worm_region)
        report = export_audit_batch(
            rows,
            client=client,
            bucket=settings.audit_worm_bucket,
            kms_key_arn=settings.audit_worm_kms_key_id,
            hmac_key=settings.audit_worm_hmac_key,
            retention_days=settings.audit_worm_retention_days,
            apply=args.apply,
        )

    report["next_after_id"] = report["last_audit_id"] if report.get("last_audit_id") is not None else args.after_id
    report["mode"] = "apply" if args.apply else "dry-run"
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

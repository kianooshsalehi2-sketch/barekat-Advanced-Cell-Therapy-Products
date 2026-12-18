#!/usr/bin/env python3
"""Create a redacted, machine-readable summary of ephemeral staging recovery evidence.

This report deliberately distinguishes CI smoke evidence from owner-controlled
off-site disaster-recovery evidence. It never copies raw log content into JSON.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

CHECK_GROUPS: dict[str, tuple[str, ...]] = {
    "staging": (
        "STAGING SETTINGS PREFLIGHT PASS",
        "STAGING SECURITY E2E PASS",
        "PHI AT-REST E2E PASS",
        "STAGING E2E PASS:",
        "S3 OBJECT ROUND-TRIP PASS:",
    ),
    "operational_recovery": (
        "OPERATIONAL RECOVERY ENVIRONMENT GUARD PASS",
        "OPERATIONAL RECOVERY PASS: API restart",
        "OPERATIONAL RECOVERY PASS: PostgreSQL restart",
        "OPERATIONAL RECOVERY PASS: Redis restart",
        "OPERATIONAL RECOVERY PASS: API after Redis restart",
        "OPERATIONAL RECOVERY PASS: Celery after Redis restart",
        "OPERATIONAL RECOVERY PASS: MinIO restart",
        "OPERATIONAL RECOVERY PASS: API after MinIO restart",
        "OPERATIONAL RECOVERY PASS: worker restart",
        "OPERATIONAL RECOVERY PASS: API, PostgreSQL, Redis, MinIO and Celery worker lifecycle",
    ),
    "backup_restore": (
        "BACKUP/RESTORE ENVIRONMENT GUARD PASS",
        "POSTGRES BACKUP/RESTORE PASS",
        "S3-COMPATIBLE SYNTHETIC OBJECT ROUND-TRIP PASS",
        "BACKUP/RESTORE SMOKE PASS:",
    ),
    "local_security_probe": (
        "LOCAL DAST + TCP SURFACE CHECK PASS",
    ),
}

FAILURE_MARKERS = (
    "POSTGRES BACKUP/RESTORE FAILED",
    "POSTGRES BACKUP/RESTORE FAILED:",
    "S3 recovery probe payload did not round-trip exactly",
    "OPERATIONAL RECOVERY FAILED",
    "Readiness did not recover after:",
    "Redis did not recover after:",
    "Celery did not recover after:",
    "S3-compatible storage did not recover after:",
    "Traceback (most recent call last):",
    "KeyError:",
)


def _group_result(text: str, markers: tuple[str, ...]) -> dict[str, Any]:
    checks = {marker: marker in text for marker in markers}
    missing = [marker for marker, passed in checks.items() if not passed]
    explicit_failure = any(marker in text for marker in FAILURE_MARKERS)
    if explicit_failure:
        status = "failed"
    elif not missing:
        status = "passed"
    else:
        status = "incomplete"
    return {
        "status": status,
        "checks": checks,
        "missing_checks": missing,
    }


def _table_fingerprints(text: str) -> dict[str, dict[str, Any]]:
    fingerprints: dict[str, dict[str, Any]] = {}
    pattern = re.compile(
        r"^(patients|car_designs|simulations|production_protocols|batch_jobs)=(\d+):([0-9a-f]{64})$",
        re.MULTILINE,
    )
    for match in pattern.finditer(text):
        fingerprints[match.group(1)] = {
            "row_count": int(match.group(2)),
            "sha256_fingerprint": match.group(3),
        }
    return fingerprints


def _postgres_backup_artifact(text: str) -> dict[str, Any] | None:
    match = re.search(
        r"POSTGRES BACKUP ARTIFACT: size_bytes=(\d+) sha256=([0-9a-f]{64})",
        text,
    )
    if match is None:
        return None
    return {"size_bytes": int(match.group(1)), "sha256": match.group(2)}


def build_report(
    log_text: str,
    *,
    commit_sha: str,
    generated_at: str | None = None,
    log_exists: bool = True,
) -> dict[str, Any]:
    groups = {
        name: _group_result(log_text, markers)
        for name, markers in CHECK_GROUPS.items()
    }
    fingerprints = _table_fingerprints(log_text)
    expected_tables = ("patients", "car_designs", "simulations", "production_protocols", "batch_jobs")
    missing_fingerprint_tables = [table for table in expected_tables if table not in fingerprints]
    backup_artifact = _postgres_backup_artifact(log_text)
    backup_group = groups["backup_restore"]
    if backup_group["status"] == "passed" and (missing_fingerprint_tables or backup_artifact is None):
        backup_group["status"] = "incomplete"
        backup_group["missing_checks"].extend(
            f"postgres_restore_fingerprint:{table}" for table in missing_fingerprint_tables
        )
        if backup_artifact is None:
            backup_group["missing_checks"].append("postgres_backup_sha256_and_size")
    explicit_failures = [marker for marker in FAILURE_MARKERS if marker in log_text]
    overall_pass = all(group["status"] == "passed" for group in groups.values()) and not explicit_failures
    overall_failed = any(group["status"] == "failed" for group in groups.values()) or bool(explicit_failures)
    overall_status = "passed" if overall_pass else "failed" if overall_failed else "incomplete"
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at or dt.datetime.now(dt.timezone.utc).isoformat(),
        "commit_sha": commit_sha,
        "scope": "ephemeral_ci_staging_only",
        "overall_status": overall_status,
        "source_log_present": log_exists,
        "source_log_sha256": hashlib.sha256(log_text.encode("utf-8")).hexdigest() if log_exists else None,
        "explicit_failure_markers": explicit_failures,
        "evidence_groups": groups,
        "postgres_backup_artifact": backup_artifact,
        "postgres_restore_fingerprints": fingerprints,
        "missing_postgres_fingerprint_tables": missing_fingerprint_tables,
        "release_gates": {
            "owner_controlled_staging_restore": "not_performed",
            "offsite_database_backup_restore": "not_evidenced",
            "offsite_object_store_snapshot_restore": "not_evidenced",
            "approved_rpo": "not_measured",
            "approved_rto": "not_measured",
            "live_kms_key_custody": "not_verified",
        },
        "interpretation": (
            "Passing this report verifies only the ephemeral CI staging workflow. "
            "It does not establish off-site disaster recovery, business-continuity RPO/RTO, "
            "production key custody, or readiness for clinical use."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True, help="staging smoke log")
    parser.add_argument("--output", required=True, help="JSON evidence output path")
    parser.add_argument(
        "--commit-sha",
        default=os.environ.get("GITHUB_SHA", "unknown"),
        help="exact source commit SHA",
    )
    args = parser.parse_args()

    log_path = Path(args.log)
    if log_path.is_file():
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        log_exists = True
    else:
        log_text = ""
        log_exists = False

    report = build_report(log_text, commit_sha=args.commit_sha, log_exists=log_exists)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(output_path)

    print(
        json.dumps(
            {
                "overall_status": report["overall_status"],
                "source_log_present": report["source_log_present"],
                "output": str(output_path),
                "rpo": report["release_gates"]["approved_rpo"],
                "rto": report["release_gates"]["approved_rto"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

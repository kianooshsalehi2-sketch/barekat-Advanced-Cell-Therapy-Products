"""Redacted, append-only audit export to an AWS S3 Object Lock bucket.

The application database remains the live audit source. This exporter copies
bounded batches to a separately administered compliance-mode WORM bucket using
the production workload identity and SSE-KMS. It never writes raw actor or
resource identifiers to the immutable export.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from botocore.config import Config

from barekat_cell_therapy.services.audit import _safe_detail

_ACTION = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_RESOURCE_TYPE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_DEFAULT_PREFIX = "cellforge-audit/v1"


class AuditWormError(RuntimeError):
    """Raised when an immutable audit export cannot be safely completed."""


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _reference(hmac_key: str, purpose: str, value: str | None) -> str | None:
    if value is None:
        return None
    message = b"cellforge:audit-worm:v1:" + purpose.encode("ascii") + b":" + value.encode("utf-8")
    return hmac.new(hmac_key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def serialize_audit_batch(rows: Iterable[Any], hmac_key: str) -> tuple[bytes, dict[str, Any]]:
    """Serialize a stable, PHI-minimized JSONL batch and return its SHA-256 manifest."""
    if not isinstance(hmac_key, str) or len(hmac_key) < 32:
        raise AuditWormError("A high-entropy audit export HMAC key is required")

    events: list[dict[str, Any]] = []
    previous_id = 0
    for row in rows:
        event_id = int(row.id)
        if event_id <= previous_id:
            raise AuditWormError("Audit rows must be strictly ordered by ascending primary key")
        previous_id = event_id

        action = str(row.action or "")
        resource_type = str(row.resource_type or "")
        if not _ACTION.fullmatch(action) or not _RESOURCE_TYPE.fullmatch(resource_type):
            raise AuditWormError("Audit row contains an invalid action or resource type")

        try:
            raw_detail = json.loads(row.detail_json or "{}")
        except (TypeError, ValueError) as exc:
            raise AuditWormError("Audit row detail is not valid JSON") from exc
        safe_detail = _safe_detail(raw_detail)

        events.append(
            {
                "audit_id": event_id,
                "occurred_at": _utc_iso(row.created_at),
                "actor_ref": _reference(hmac_key, "actor", row.actor_id),
                "action": action,
                "resource_type": resource_type,
                "resource_ref": _reference(hmac_key, "resource", row.resource_id),
                "detail": safe_detail,
            }
        )

    if not events:
        return b"", {
            "event_count": 0,
            "first_audit_id": None,
            "last_audit_id": None,
            "sha256": hashlib.sha256(b"").hexdigest(),
        }

    body = ("\n".join(json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False) for event in events) + "\n").encode("utf-8")
    manifest = {
        "event_count": len(events),
        "first_audit_id": events[0]["audit_id"],
        "last_audit_id": events[-1]["audit_id"],
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    return body, manifest


def _aws_error_code(exc: Exception) -> tuple[str | None, int | None]:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return None, None
    error = response.get("Error", {})
    metadata = response.get("ResponseMetadata", {})
    code = error.get("Code") if isinstance(error, dict) else None
    status = metadata.get("HTTPStatusCode") if isinstance(metadata, dict) else None
    return (str(code) if code is not None else None, int(status) if status is not None else None)


def _verify_bucket_is_versioned_and_locked(client: Any, bucket: str) -> None:
    try:
        versioning = client.get_bucket_versioning(Bucket=bucket)
        if versioning.get("Status") != "Enabled":
            raise AuditWormError("Audit WORM bucket versioning must be Enabled")
        lock = client.get_object_lock_configuration(Bucket=bucket)
        configuration = lock.get("ObjectLockConfiguration", {})
        if configuration.get("ObjectLockEnabled") != "Enabled":
            raise AuditWormError("Audit WORM bucket must have S3 Object Lock enabled")
    except AuditWormError:
        raise
    except Exception as exc:
        raise AuditWormError("Audit WORM bucket versioning/Object Lock preflight failed") from exc


def _verify_locked_object(
    client: Any,
    *,
    bucket: str,
    key: str,
    version_id: str,
    expected_sha256: str,
    kms_key_arn: str,
    minimum_retain_until: datetime,
) -> None:
    try:
        head = client.head_object(Bucket=bucket, Key=key, VersionId=version_id)
        if head.get("ServerSideEncryption") != "aws:kms" or head.get("SSEKMSKeyId") != kms_key_arn:
            raise AuditWormError("Audit WORM object is not encrypted with the configured SSE-KMS key")
        retention = client.get_object_retention(
            Bucket=bucket,
            Key=key,
            VersionId=version_id,
        )["Retention"]
        retain_until = retention.get("RetainUntilDate")
        if retention.get("Mode") != "COMPLIANCE" or not isinstance(retain_until, datetime):
            raise AuditWormError("Audit export is not protected by S3 COMPLIANCE retention")
        if retain_until.tzinfo is None:
            retain_until = retain_until.replace(tzinfo=timezone.utc)
        if retain_until.astimezone(timezone.utc) < minimum_retain_until:
            raise AuditWormError("Audit export retention is shorter than the configured policy")

        response = client.get_object(Bucket=bucket, Key=key, VersionId=version_id)
        stored = response["Body"].read()
        if hashlib.sha256(stored).hexdigest() != expected_sha256:
            raise AuditWormError("Audit WORM object read-back SHA-256 verification failed")
    except AuditWormError:
        raise
    except Exception as exc:
        raise AuditWormError("Audit WORM object retention/read-back verification failed") from exc


def export_audit_batch(
    rows: Iterable[Any],
    *,
    client: Any,
    bucket: str,
    kms_key_arn: str,
    hmac_key: str,
    retention_days: int,
    apply: bool = False,
    now: datetime | None = None,
    prefix: str = _DEFAULT_PREFIX,
) -> dict[str, Any]:
    """Preflight and optionally write one immutable, compliance-retained audit batch."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket or ""):
        raise AuditWormError("Audit WORM bucket name is invalid")
    if not re.fullmatch(r"arn:[A-Za-z0-9-]+:kms:[a-z0-9-]+:[0-9]{12}:key/[A-Za-z0-9-]+", kms_key_arn or ""):
        raise AuditWormError("Audit WORM SSE-KMS key must be a full key ARN")
    if not isinstance(retention_days, int) or isinstance(retention_days, bool) or not 365 <= retention_days <= 36500:
        raise AuditWormError("Audit WORM retention must be between 365 and 36500 days")
    if not re.fullmatch(r"[A-Za-z0-9/_-]{1,120}", prefix or "") or ".." in prefix.split("/"):
        raise AuditWormError("Audit WORM object prefix is invalid")

    _verify_bucket_is_versioned_and_locked(client, bucket)
    body, manifest = serialize_audit_batch(rows, hmac_key)
    if not manifest["event_count"]:
        return {"status": "no_new_events", **manifest, "apply": apply}

    object_key = (
        f"{prefix.strip('/')}/"
        f"{manifest['first_audit_id']:020d}-{manifest['last_audit_id']:020d}-"
        f"{manifest['sha256']}.jsonl"
    )
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    retain_until = now_utc + timedelta(days=retention_days)

    if not apply:
        return {
            "status": "dry_run",
            "bucket": bucket,
            "object_key": object_key,
            "retention_mode": "COMPLIANCE",
            "retain_until": retain_until.isoformat(),
            **manifest,
            "apply": False,
        }

    # Idempotently accept an existing identical object only when its retention is
    # already at least as strong as today's configured policy.
    try:
        existing = client.head_object(Bucket=bucket, Key=object_key)
        existing_version = existing.get("VersionId")
        existing_metadata = existing.get("Metadata", {})
    except Exception as exc:
        code, status_code = _aws_error_code(exc)
        if code not in {"404", "NoSuchKey", "NotFound"} and status_code != 404:
            raise AuditWormError("Could not inspect a prior immutable audit export") from exc
        existing = None
        existing_version = None
        existing_metadata = {}

    if existing is not None and (
        not existing_version or existing_metadata.get("sha256") != manifest["sha256"]
    ):
        raise AuditWormError("An existing WORM object key has conflicting version or SHA-256 metadata")

    if existing is not None and existing_version:
        try:
            retention = client.get_object_retention(
                Bucket=bucket,
                Key=object_key,
                VersionId=existing_version,
            )["Retention"]
            old_until = retention.get("RetainUntilDate")
            if old_until and old_until.tzinfo is None:
                old_until = old_until.replace(tzinfo=timezone.utc)
            if (
                retention.get("Mode") == "COMPLIANCE"
                and isinstance(old_until, datetime)
                and old_until.astimezone(timezone.utc) >= retain_until
            ):
                _verify_locked_object(
                    client,
                    bucket=bucket,
                    key=object_key,
                    version_id=existing_version,
                    expected_sha256=manifest["sha256"],
                    kms_key_arn=kms_key_arn,
                    minimum_retain_until=retain_until,
                )
                return {
                    "status": "already_present",
                    "bucket": bucket,
                    "object_key": object_key,
                    "version_id": existing_version,
                    "retention_mode": "COMPLIANCE",
                    "retain_until": old_until.astimezone(timezone.utc).isoformat(),
                    **manifest,
                    "apply": True,
                }
        except AuditWormError:
            raise
        except Exception as exc:
            raise AuditWormError("Could not verify an existing immutable audit export") from exc

    checksum = base64.b64encode(bytes.fromhex(manifest["sha256"])).decode("ascii")
    try:
        written = client.put_object(
            Bucket=bucket,
            Key=object_key,
            Body=body,
            ContentType="application/x-ndjson",
            Metadata={
                "sha256": manifest["sha256"],
                "schema-version": "1",
                "event-count": str(manifest["event_count"]),
                "first-audit-id": str(manifest["first_audit_id"]),
                "last-audit-id": str(manifest["last_audit_id"]),
            },
            ChecksumSHA256=checksum,
            ServerSideEncryption="aws:kms",
            SSEKMSKeyId=kms_key_arn,
            ObjectLockMode="COMPLIANCE",
            ObjectLockRetainUntilDate=retain_until,
        )
        version_id = written.get("VersionId")
        if not version_id:
            raise AuditWormError("S3 did not return a version ID for the immutable audit export")
        _verify_locked_object(
            client,
            bucket=bucket,
            key=object_key,
            version_id=version_id,
            expected_sha256=manifest["sha256"],
            kms_key_arn=kms_key_arn,
            minimum_retain_until=retain_until,
        )
    except AuditWormError:
        raise
    except Exception as exc:
        raise AuditWormError("Immutable audit export write or verification failed") from exc

    return {
        "status": "uploaded_and_verified",
        "bucket": bucket,
        "object_key": object_key,
        "version_id": version_id,
        "retention_mode": "COMPLIANCE",
        "retain_until": retain_until.isoformat(),
        **manifest,
        "apply": True,
    }


def create_audit_worm_client(region: str):
    """Create an S3 client via the AWS workload identity/default credential chain."""
    import boto3

    return boto3.client(
        "s3",
        region_name=region,
        config=Config(
            signature_version="s3v4",
            connect_timeout=3,
            read_timeout=10,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )

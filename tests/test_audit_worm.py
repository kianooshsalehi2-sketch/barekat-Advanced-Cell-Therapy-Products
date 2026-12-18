"""Tests for the production immutable audit export path."""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from barekat_cell_therapy.services.audit_worm import (
    AuditWormError,
    export_audit_batch,
    serialize_audit_batch,
)


class MissingObjectError(Exception):
    response = {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}


class FakeS3:
    def __init__(self):
        self.versioning = "Enabled"
        self.object_lock = "Enabled"
        self.objects = {}
        self.put_calls = []

    def get_bucket_versioning(self, Bucket):
        return {"Status": self.versioning}

    def get_object_lock_configuration(self, Bucket):
        return {"ObjectLockConfiguration": {"ObjectLockEnabled": self.object_lock}}

    def head_object(self, Bucket, Key, VersionId=None):
        if Key not in self.objects:
            raise MissingObjectError("not found")
        item = self.objects[Key]
        return {
            "VersionId": item["VersionId"],
            "Metadata": item["Metadata"],
            "ServerSideEncryption": item.get("ServerSideEncryption"),
            "SSEKMSKeyId": item.get("SSEKMSKeyId"),
        }

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        self.objects[kwargs["Key"]] = {
            "VersionId": "worm-version-1",
            "Metadata": kwargs["Metadata"],
            "ServerSideEncryption": kwargs["ServerSideEncryption"],
            "SSEKMSKeyId": kwargs["SSEKMSKeyId"],
            "Body": kwargs["Body"],
            "Retention": {
                "Mode": kwargs["ObjectLockMode"],
                "RetainUntilDate": kwargs["ObjectLockRetainUntilDate"],
            },
        }
        return {"VersionId": "worm-version-1"}

    def get_object_retention(self, Bucket, Key, VersionId):
        assert VersionId == self.objects[Key]["VersionId"]
        return {"Retention": self.objects[Key]["Retention"]}

    def get_object(self, Bucket, Key, VersionId):
        assert VersionId == self.objects[Key]["VersionId"]
        return {"Body": io.BytesIO(self.objects[Key]["Body"])}


def _rows():
    timestamp = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    return [
        SimpleNamespace(
            id=10, actor_id="USR_1234567890", action="patient.read",
            resource_type="patient", resource_id="cf-patient-hmac-source",
            detail_json='{"reason":"missing_patient_grant","email":"private@example.test","password":"do-not-export"}',
            created_at=timestamp,
        ),
        SimpleNamespace(
            id=11, actor_id="USR_1234567890", action="auth.logout",
            resource_type="user", resource_id="USR_1234567890",
            detail_json='{"reason":"invalid_credentials","status":401}',
            created_at=timestamp + timedelta(seconds=1),
        ),
    ]


def _arguments(client, **overrides):
    values = {
        "client": client,
        "bucket": "cellforge-audit-worm",
        "kms_key_arn": "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab",
        "hmac_key": "WormAuditHmacKey_2026_4xG7pR2nQ9vL8kM5",
        "retention_days": 3650,
        "now": datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc),
    }
    values.update(overrides)
    return values


def test_serialized_audit_batch_hmacs_all_identifiers_and_allowlists_details():
    body, manifest = serialize_audit_batch(_rows(), "WormAuditHmacKey_2026_4xG7pR2nQ9vL8kM5")
    assert manifest["event_count"] == 2
    assert manifest["first_audit_id"] == 10
    assert manifest["last_audit_id"] == 11
    assert len(manifest["sha256"]) == 64
    assert b"USR_1234567890" not in body
    assert b"cf-patient-hmac-source" not in body
    assert b"private@example.test" not in body
    assert b"do-not-export" not in body
    assert b"missing_patient_grant" in body


def test_dry_run_checks_bucket_controls_without_writing():
    client = FakeS3()
    report = export_audit_batch(_rows(), **_arguments(client), apply=False)
    assert report["status"] == "dry_run"
    assert report["object_key"].endswith(".jsonl")
    assert report["retention_mode"] == "COMPLIANCE"
    assert client.put_calls == []


def test_apply_writes_sse_kms_compliance_object_and_verifies_readback():
    client = FakeS3()
    report = export_audit_batch(_rows(), **_arguments(client), apply=True)
    assert report["status"] == "uploaded_and_verified"
    assert report["version_id"] == "worm-version-1"
    assert report["retention_mode"] == "COMPLIANCE"
    call = client.put_calls[0]
    assert call["ServerSideEncryption"] == "aws:kms"
    assert call["SSEKMSKeyId"].startswith("arn:aws:kms:")
    assert call["ObjectLockMode"] == "COMPLIANCE"
    assert call["ObjectLockRetainUntilDate"] == datetime(2036, 12, 15, 12, 0, tzinfo=timezone.utc)
    assert call["ChecksumSHA256"]


def test_identical_batch_export_is_idempotent_when_retention_is_sufficient():
    client = FakeS3()
    arguments = _arguments(client)
    first = export_audit_batch(_rows(), **arguments, apply=True)
    second = export_audit_batch(_rows(), **arguments, apply=True)
    assert first["status"] == "uploaded_and_verified"
    assert second["status"] == "already_present"
    assert len(client.put_calls) == 1


def test_export_fails_closed_without_bucket_versioning_or_object_lock():
    client = FakeS3()
    client.versioning = "Suspended"
    with pytest.raises(AuditWormError, match="versioning must be Enabled"):
        export_audit_batch(_rows(), **_arguments(client), apply=True)
    assert client.put_calls == []

    client = FakeS3()
    client.object_lock = "Disabled"
    with pytest.raises(AuditWormError, match="Object Lock enabled"):
        export_audit_batch(_rows(), **_arguments(client), apply=True)
    assert client.put_calls == []


def test_export_rejects_unsorted_audit_rows():
    rows = list(reversed(_rows()))
    with pytest.raises(AuditWormError, match="strictly ordered"):
        serialize_audit_batch(rows, "WormAuditHmacKey_2026_4xG7pR2nQ9vL8kM5")


def test_export_fails_closed_when_readback_differs():
    class TamperedS3(FakeS3):
        def get_object(self, Bucket, Key, VersionId):
            return {"Body": io.BytesIO(b"tampered bytes")}

    with pytest.raises(AuditWormError, match="read-back SHA-256"):
        export_audit_batch(_rows(), **_arguments(TamperedS3()), apply=True)


def test_export_fails_closed_when_existing_object_metadata_conflicts():
    client = FakeS3()
    client.objects['cellforge-audit/v1/conflict.jsonl'] = {
        'VersionId': 'existing-version',
        'Metadata': {'sha256': '0' * 64},
        'ServerSideEncryption': 'aws:kms',
        'SSEKMSKeyId': 'arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab',
        'Body': b'old bytes',
        'Retention': {
            'Mode': 'COMPLIANCE',
            'RetainUntilDate': datetime(2036, 12, 15, 12, 0, tzinfo=timezone.utc),
        },
    }
    # Force the deterministic target key to collide with the injected object.
    import hashlib
    body, manifest = serialize_audit_batch(_rows(), 'WormAuditHmacKey_2026_4xG7pR2nQ9vL8kM5')
    digest = manifest['sha256']
    client.objects.clear()
    key = f"cellforge-audit/v1/{manifest['first_audit_id']:020d}-{manifest['last_audit_id']:020d}-{digest}.jsonl"
    client.objects[key] = {
        'VersionId': 'existing-version',
        'Metadata': {'sha256': '0' * 64},
        'ServerSideEncryption': 'aws:kms',
        'SSEKMSKeyId': 'arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab',
        'Body': body,
        'Retention': {
            'Mode': 'COMPLIANCE',
            'RetainUntilDate': datetime(2036, 12, 15, 12, 0, tzinfo=timezone.utc),
        },
    }
    with pytest.raises(AuditWormError, match='conflicting version or SHA-256 metadata'):
        export_audit_batch(_rows(), **_arguments(client), apply=True)
    assert client.put_calls == []

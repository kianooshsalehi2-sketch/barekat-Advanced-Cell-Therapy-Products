"""KMS envelope encryption for PHI fields and stored objects.

Each value receives a fresh AES-256 data key from AWS KMS. The data key is
used locally with AES-256-GCM and only its KMS-wrapped form is persisted.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

import boto3
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import inspect, text
from sqlalchemy.types import Text, TypeDecorator

from barekat_cell_therapy.core.config import get_settings

ENVELOPE_PREFIX = "CFPHI1:"

# This map is also used by the one-time plaintext-to-ciphertext migration script.
# Patient identifiers remain opaque pseudonyms; direct identifiers must never be
# submitted as patient_id values.
PHI_DB_FIELDS: dict[str, dict[str, str]] = {
    "patients": {
        "hla_profile_json": "json",
        "antigen_expression_json": "json",
        "best_target_antigen": "str",
    },
    "car_designs": {
        "target_antigen": "str",
        "scfv_affinity": "float",
        "costimulatory_domains": "str",
        "design_json": "json",
    },
    "simulations": {
        "response_probability": "float",
        "predicted_response": "bool",
        "crs_grade": "int",
        "neurotoxicity_risk": "float",
        "efficacy_score": "float",
        "safety_score": "float",
        "longitudinal_json": "json",
        "explanation_json": "json",
    },
    "production_protocols": {
        "vector_type": "str",
        "transduction_efficiency": "float",
        "target_cell_dose": "float",
        "protocol_json": "json",
    },
    "batch_jobs": {"results_json": "json"},
    "audit_logs": {"detail_json": "json"},
}


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value.encode("ascii"))


def _canonical_context(context: dict[str, str]) -> bytes:
    return json.dumps(context, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _plain_to_db(value: Any, value_kind: str) -> str:
    if value_kind in {"str", "json"}:
        return str(value)
    if value_kind == "float":
        return repr(float(value))
    if value_kind == "int":
        return str(int(value))
    if value_kind == "bool":
        return "true" if bool(value) else "false"
    raise ValueError(f"Unsupported encrypted field type: {value_kind}")


def _plain_from_db(value: Any, value_kind: str) -> Any:
    if value_kind in {"str", "json"}:
        return str(value)
    if value_kind == "float":
        return float(value)
    if value_kind == "int":
        return int(value)
    if value_kind == "bool":
        normalized = str(value).strip().lower()
        if normalized in {"true", "1", "t", "yes"}:
            return True
        if normalized in {"false", "0", "f", "no"}:
            return False
        raise ValueError("Invalid plaintext boolean in encrypted PHI field")
    raise ValueError(f"Unsupported encrypted field type: {value_kind}")


class KmsEnvelopeCipher:
    """Encrypt data with per-value AES-GCM keys wrapped by AWS KMS."""

    def __init__(self, key_id: str, region: str, kms_client: Any | None = None):
        if not key_id or not region:
            raise RuntimeError("PHI KMS key ID and region must be configured")
        self.key_id = key_id
        self.region = region
        self.client = kms_client or boto3.client("kms", region_name=region)

    @staticmethod
    def _context(field_context: str) -> dict[str, str]:
        if field_context.startswith("storage:"):
            # Never place raw object keys or patient pseudonyms in CloudTrail context.
            object_key_hash = hashlib.sha256(field_context.removeprefix("storage:").encode("utf-8")).hexdigest()
            return {
                "application": "CellForge",
                "field": "storage-object",
                "object_key_sha256": object_key_hash,
            }
        return {"application": "CellForge", "field": field_context}

    def encrypt_bytes(self, plaintext: bytes, field_context: str) -> str:
        context = self._context(field_context)
        generated = self.client.generate_data_key(
            KeyId=self.key_id,
            KeySpec="AES_256",
            EncryptionContext=context,
        )
        data_key = bytearray(generated["Plaintext"])
        nonce = os.urandom(12)
        try:
            ciphertext = AESGCM(bytes(data_key)).encrypt(
                nonce, plaintext, _canonical_context(context)
            )
            envelope = {
                "v": 1,
                "key_id": generated.get("KeyId", self.key_id),
                "edk": _b64encode(generated["CiphertextBlob"]),
                "nonce": _b64encode(nonce),
                "ct": _b64encode(ciphertext),
            }
            encoded = json.dumps(envelope, separators=(",", ":")).encode("utf-8")
            return ENVELOPE_PREFIX + _b64encode(encoded)
        finally:
            for index in range(len(data_key)):
                data_key[index] = 0

    def decrypt_bytes(self, envelope_value: str | bytes, field_context: str) -> bytes:
        if isinstance(envelope_value, bytes):
            envelope_value = envelope_value.decode("utf-8")
        if not envelope_value.startswith(ENVELOPE_PREFIX):
            raise ValueError("PHI ciphertext envelope is missing; plaintext fallback is forbidden")
        try:
            envelope = json.loads(_b64decode(envelope_value[len(ENVELOPE_PREFIX) :]))
            if envelope.get("v") != 1:
                raise ValueError("Unsupported PHI envelope version")
            context = self._context(field_context)
            decrypted = self.client.decrypt(
                CiphertextBlob=_b64decode(envelope["edk"]),
                EncryptionContext=context,
            )
            data_key = bytearray(decrypted["Plaintext"])
            try:
                return AESGCM(bytes(data_key)).decrypt(
                    _b64decode(envelope["nonce"]),
                    _b64decode(envelope["ct"]),
                    _canonical_context(context),
                )
            finally:
                for index in range(len(data_key)):
                    data_key[index] = 0
        except Exception as exc:
            raise RuntimeError(
                f"PHI decryption failed for field context {field_context}; refusing plaintext fallback"
            ) from exc

    def encrypt_value(self, value: Any, field_context: str) -> str:
        payload = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        return self.encrypt_bytes(payload, field_context)

    def decrypt_value(self, envelope_value: str, field_context: str) -> Any:
        return json.loads(self.decrypt_bytes(envelope_value, field_context).decode("utf-8"))

    def rewrap_envelope(self, envelope_value: str, field_context: str) -> str:
        """Re-wrap an existing data key under the currently configured KMS key."""
        if not envelope_value.startswith(ENVELOPE_PREFIX):
            raise ValueError("Cannot re-wrap an unencrypted PHI value")
        payload = json.loads(_b64decode(envelope_value[len(ENVELOPE_PREFIX) :]))
        context = self._context(field_context)
        result = self.client.re_encrypt(
            CiphertextBlob=_b64decode(payload["edk"]),
            DestinationKeyId=self.key_id,
            SourceEncryptionContext=context,
            DestinationEncryptionContext=context,
        )
        payload["key_id"] = result.get("KeyId", self.key_id)
        payload["edk"] = _b64encode(result["CiphertextBlob"])
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return ENVELOPE_PREFIX + _b64encode(encoded)

    def verify_managed_key(self) -> dict[str, str]:
        """Fail closed unless a customer-managed, symmetric, rotating KMS key is usable."""
        metadata = self.client.describe_key(KeyId=self.key_id)["KeyMetadata"]
        required = {
            "KeyState": "Enabled",
            "KeyManager": "CUSTOMER",
            "KeyUsage": "ENCRYPT_DECRYPT",
            "KeySpec": "SYMMETRIC_DEFAULT",
        }
        for field, expected in required.items():
            if metadata.get(field) != expected:
                raise RuntimeError(f"PHI KMS key policy check failed: {field} must be {expected}")
        rotation = self.client.get_key_rotation_status(KeyId=self.key_id)
        if not rotation.get("KeyRotationEnabled", False):
            raise RuntimeError("PHI KMS automatic key-material rotation must be enabled")
        return {
            "key_id": str(metadata.get("KeyId", self.key_id)),
            "key_manager": str(metadata["KeyManager"]),
            "key_usage": str(metadata["KeyUsage"]),
            "rotation_enabled": "true",
        }


@lru_cache(maxsize=4)
def _cached_cipher(key_id: str, region: str) -> KmsEnvelopeCipher:
    return KmsEnvelopeCipher(key_id=key_id, region=region)


def get_phi_cipher() -> KmsEnvelopeCipher:
    settings = get_settings()
    return _cached_cipher(settings.phi_kms_key_id, settings.phi_kms_region)


class EncryptedValue(TypeDecorator):
    """Transparent text-column encryption with a strict no-plaintext production path."""

    impl = Text
    cache_ok = True

    def __init__(self, field_context: str, value_kind: str = "str"):
        if value_kind not in {"str", "json", "float", "int", "bool"}:
            raise ValueError(f"Unsupported encrypted field type: {value_kind}")
        self.field_context = field_context
        self.value_kind = value_kind
        super().__init__()

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        settings = get_settings()
        if settings.phi_encryption_enabled:
            return get_phi_cipher().encrypt_value(value, self.field_context)
        return _plain_to_db(value, self.value_kind)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        settings = get_settings()
        if str(value).startswith(ENVELOPE_PREFIX):
            if not settings.phi_encryption_enabled:
                raise RuntimeError("Encrypted PHI encountered while PHI_ENCRYPTION_ENABLED is false")
            return get_phi_cipher().decrypt_value(str(value), self.field_context)
        if settings.phi_encryption_enabled:
            raise RuntimeError(
                f"Unencrypted PHI detected in {self.field_context}; run the PHI migration before startup"
            )
        return _plain_from_db(value, self.value_kind)


def verify_database_phi_encryption(engine: Any) -> dict[str, int]:
    """Check every configured PHI column using raw SQL (without ORM decryption)."""
    inspector = inspect(engine)
    encrypted_rows = 0
    for table, fields in PHI_DB_FIELDS.items():
        if not inspector.has_table(table):
            raise RuntimeError(f"PHI schema table missing: {table}; run Alembic migrations")
        available = {column["name"] for column in inspector.get_columns(table)}
        for column in fields:
            if column not in available:
                raise RuntimeError(f"PHI schema column missing: {table}.{column}")
            query = text(
                f'SELECT 1 FROM "{table}" WHERE "{column}" IS NOT NULL '
                f'AND CAST("{column}" AS TEXT) NOT LIKE :prefix LIMIT 1'
            )
            with engine.connect() as connection:
                leaked = connection.execute(query, {"prefix": ENVELOPE_PREFIX + "%"}).first()
            if leaked:
                raise RuntimeError(
                    f"Plaintext PHI remains in {table}.{column}; run scripts/migrate_phi_encryption.py"
                )
            with engine.connect() as connection:
                encrypted_rows += int(
                    connection.execute(
                        text(f'SELECT COUNT(*) FROM "{table}" WHERE "{column}" LIKE :prefix'),
                        {"prefix": ENVELOPE_PREFIX + "%"},
                    ).scalar_one()
                )
    return {"encrypted_field_values": encrypted_rows}


def _require_random_pseudonym(value: Any, source: str) -> None:
    try:
        parsed = UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise RuntimeError(f"Non-pseudonymous patient identifier found in {source}") from exc
    if parsed.version not in {4, 7} or str(parsed) != str(value).lower():
        raise RuntimeError(f"Non-random or non-canonical patient identifier found in {source}")


def verify_patient_pseudonyms(engine: Any) -> dict[str, int]:
    """Reject non-random patient identifiers in rows, audit events and object paths."""
    inspector = inspect(engine)
    checked = 0
    for table in ("patients", "car_designs", "simulations", "production_protocols"):
        if not inspector.has_table(table):
            raise RuntimeError(f"Patient-reference table missing: {table}")
        with engine.connect() as connection:
            rows = connection.execute(text(f'SELECT id, patient_id FROM "{table}"')).all()
        for row_id, value in rows:
            _require_random_pseudonym(value, f"{table} row {row_id}")
            checked += 1

    if not inspector.has_table("audit_logs"):
        raise RuntimeError("Audit log table missing")
    with engine.connect() as connection:
        audit_rows = connection.execute(
            text("SELECT id, resource_id FROM audit_logs WHERE resource_type='patient' AND resource_id IS NOT NULL")
        ).all()
    for row_id, value in audit_rows:
        _require_random_pseudonym(value, f"patient audit event {row_id}")
        checked += 1

    settings = get_settings()
    if settings.storage_backend == "local":
        storage_root = Path(settings.local_storage_dir).resolve()
        if storage_root.exists():
            for path in storage_root.rglob("*"):
                if not path.is_file() or path.is_symlink():
                    continue
                relative = path.relative_to(storage_root)
                parts = relative.parts
                if parts and parts[0] == "profiles":
                    _require_random_pseudonym(Path(parts[-1]).stem, f"storage object {relative}")
                    checked += 1
                elif len(parts) >= 2 and parts[0] == "protocols":
                    _require_random_pseudonym(parts[1], f"storage object {relative}")
                    checked += 1
    else:
        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key or None,
            aws_secret_access_key=settings.s3_secret_key or None,
            region_name=settings.s3_region,
        )
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=settings.s3_bucket):
            for item in page.get("Contents", []):
                key = str(item["Key"])
                parts = key.split("/")
                if parts and parts[0] == "profiles" and len(parts) >= 2:
                    _require_random_pseudonym(Path(parts[-1]).stem, f"S3 object {key}")
                    checked += 1
                elif len(parts) >= 2 and parts[0] == "protocols":
                    _require_random_pseudonym(parts[1], f"S3 object {key}")
                    checked += 1
    return {"patient_pseudonyms_verified": checked}


def verify_storage_phi_encryption() -> dict[str, int]:
    """Check local files or S3 objects are encrypted before production starts."""
    settings = get_settings()
    checked = 0
    if settings.storage_backend == "local":
        root = Path(settings.local_storage_dir).resolve()
        if root.exists():
            for path in root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    with path.open("rb") as handle:
                        prefix = handle.read(len(ENVELOPE_PREFIX))
                    if not prefix.startswith(ENVELOPE_PREFIX.encode("ascii")):
                        raise RuntimeError(f"Unencrypted PHI object found: {path.name}")
                    checked += 1
    else:
        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key or None,
            aws_secret_access_key=settings.s3_secret_key or None,
            region_name=settings.s3_region,
        )
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=settings.s3_bucket):
            for item in page.get("Contents", []):
                result = client.get_object(
                    Bucket=settings.s3_bucket,
                    Key=item["Key"],
                    Range=f"bytes=0-{len(ENVELOPE_PREFIX) - 1}",
                )
                prefix = result["Body"].read(len(ENVELOPE_PREFIX))
                if not prefix.startswith(ENVELOPE_PREFIX.encode("ascii")):
                    raise RuntimeError("Unencrypted PHI object found in configured object storage")
                checked += 1
    return {"encrypted_storage_objects": checked}


__all__ = [
    "ENVELOPE_PREFIX",
    "PHI_DB_FIELDS",
    "EncryptedValue",
    "KmsEnvelopeCipher",
    "get_phi_cipher",
    "verify_database_phi_encryption",
    "verify_storage_phi_encryption",
    "verify_patient_pseudonyms",
]

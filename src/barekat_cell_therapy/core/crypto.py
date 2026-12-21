"""Versioned AES-256-GCM PHI encryption with local and AWS KMS envelope providers."""

from __future__ import annotations

import base64
import os
from functools import lru_cache

import boto3
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from barekat_cell_therapy.core.config import Settings, get_settings

DB_LOCAL_PREFIX = "CFDB1"
DB_KMS_PREFIX = "CFDB2"
OBJECT_LOCAL_PREFIX = b"CFOBJ1"
OBJECT_KMS_PREFIX = b"CFOBJ2"
DB_AAD = b"cellforge:database-field:v1"
KMS_CONTEXTS = {
    "database": {"Application": "CellForge", "Purpose": "PHI-Database-Field"},
    "object": {"Application": "CellForge", "Purpose": "PHI-Object-Storage"},
}


class EncryptionError(RuntimeError):
    """Raised when ciphertext cannot be authenticated or plaintext is found in a protected path."""


@lru_cache(maxsize=16)
def _local_keyring(raw: str, active_key_id: str) -> tuple[dict[str, bytes], str]:
    return Settings.decode_phi_keyring(raw, active_key_id), active_key_id


def _local_keys_for_new_writes() -> tuple[dict[str, bytes], str]:
    settings = get_settings()
    if not settings.phi_encryption_enabled or settings.phi_key_provider != "local":
        raise EncryptionError("Local PHI key provider is not active")
    return _local_keyring(settings.phi_encryption_keys, settings.phi_encryption_active_key_id)


def _local_keys_for_legacy_reads() -> tuple[dict[str, bytes], str]:
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise EncryptionError("PHI encryption is disabled")
    if settings.phi_key_provider == "local":
        raw = settings.phi_encryption_keys
        active = settings.phi_encryption_active_key_id
    else:
        raw = getattr(settings, "phi_legacy_local_keys", "{}")
        active = getattr(settings, "phi_legacy_local_active_key_id", "v1")
    if raw == "{}":
        raise EncryptionError("Legacy local encryption keys are not configured for this KMS cutover")
    return _local_keyring(raw, active)


@lru_cache(maxsize=4)
def _kms_client(region: str):
    return boto3.client("kms", region_name=region)


@lru_cache(maxsize=16)
def _kms_data_key(region: str, key_id: str, purpose: str) -> tuple[bytes, bytes, str]:
    """Cache a wrapped 256-bit DEK per process, KMS key and use."""
    if purpose not in KMS_CONTEXTS:
        raise EncryptionError("Unsupported KMS encryption purpose")
    try:
        response = _kms_client(region).generate_data_key(
            KeyId=key_id,
            KeySpec="AES_256",
            EncryptionContext=KMS_CONTEXTS[purpose],
        )
        plaintext = response["Plaintext"]
        wrapped = response["CiphertextBlob"]
        canonical_key_id = response["KeyId"]
        if len(plaintext) != 32 or not wrapped or not canonical_key_id:
            raise EncryptionError("KMS returned an invalid AES-256 data key")
        return plaintext, wrapped, canonical_key_id
    except EncryptionError:
        raise
    except Exception as exc:
        raise EncryptionError("AWS KMS GenerateDataKey failed") from exc


@lru_cache(maxsize=128)
def _kms_unwrap_data_key(
    region: str,
    key_id: str,
    wrapped_data_key: bytes,
    purpose: str,
) -> bytes:
    if purpose not in KMS_CONTEXTS:
        raise EncryptionError("Unsupported KMS decryption purpose")
    try:
        response = _kms_client(region).decrypt(
            CiphertextBlob=wrapped_data_key,
            KeyId=key_id,
            EncryptionContext=KMS_CONTEXTS[purpose],
        )
        if response.get("KeyId") != key_id:
            raise EncryptionError("KMS decrypted the data key with an unexpected KMS key")
        plaintext = response["Plaintext"]
        if len(plaintext) != 32:
            raise EncryptionError("KMS returned an invalid AES-256 data key")
        return plaintext
    except EncryptionError:
        raise
    except Exception as exc:
        raise EncryptionError("AWS KMS Decrypt failed") from exc


def clear_kms_key_caches() -> None:
    """Test helper and operational hook used after changing key-provider settings."""
    _kms_data_key.cache_clear()
    _kms_unwrap_data_key.cache_clear()


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii")


def _decode_payload(encoded: bytes | str) -> bytes:
    try:
        return base64.b64decode(encoded, altchars=b"-_", validate=True)
    except (ValueError, TypeError) as exc:
        raise EncryptionError("Ciphertext has invalid base64 encoding") from exc


def _kms_encrypt(plaintext: bytes, aad: bytes, purpose: str) -> tuple[str, bytes, bytes]:
    settings = get_settings()
    if not settings.phi_encryption_enabled or settings.phi_key_provider != "aws-kms":
        raise EncryptionError("AWS KMS PHI key provider is not active")
    if not settings.phi_kms_key_id or not settings.phi_kms_region:
        raise EncryptionError("AWS KMS key ID and region are not configured")
    data_key, wrapped_key, key_id = _kms_data_key(
        settings.phi_kms_region, settings.phi_kms_key_id, purpose
    )
    nonce = os.urandom(12)
    ciphertext = AESGCM(data_key).encrypt(nonce, plaintext, aad + b":" + key_id.encode("utf-8"))
    return key_id, wrapped_key, nonce + ciphertext


def _kms_decrypt(
    key_id: str,
    wrapped_key: bytes,
    nonce_and_ciphertext: bytes,
    aad: bytes,
    purpose: str,
) -> bytes:
    settings = get_settings()
    if len(nonce_and_ciphertext) < 28:
        raise EncryptionError("KMS ciphertext is truncated")
    if not settings.phi_kms_region:
        raise EncryptionError("AWS KMS region is not configured")
    data_key = _kms_unwrap_data_key(
        settings.phi_kms_region, key_id, wrapped_key, purpose
    )
    try:
        return AESGCM(data_key).decrypt(
            nonce_and_ciphertext[:12],
            nonce_and_ciphertext[12:],
            aad + b":" + key_id.encode("utf-8"),
        )
    except InvalidTag as exc:
        raise EncryptionError("KMS ciphertext authentication failed") from exc


def _parse_kms_envelope(value: str | bytes, expected_prefix: str | bytes):
    delimiter = "|" if isinstance(value, str) else b"|"
    parts = value.split(delimiter, 3)
    if len(parts) != 4 or parts[0] != expected_prefix:
        raise EncryptionError("KMS ciphertext envelope is malformed")
    try:
        key_id = _decode_payload(parts[1]).decode("utf-8")
        wrapped_key = _decode_payload(parts[2])
        nonce_and_ciphertext = _decode_payload(parts[3])
    except (UnicodeDecodeError, EncryptionError) as exc:
        raise EncryptionError("KMS ciphertext envelope contains invalid metadata") from exc
    if not key_id or not wrapped_key or len(nonce_and_ciphertext) < 28:
        raise EncryptionError("KMS ciphertext envelope is truncated")
    return key_id, wrapped_key, nonce_and_ciphertext


def is_encrypted_db_text(value: str) -> bool:
    """Recognize only envelopes whose authentication tag validates successfully."""
    if not isinstance(value, str):
        return False
    if value.startswith(DB_LOCAL_PREFIX + "|") or value.startswith(DB_KMS_PREFIX + "|"):
        decrypt_db_text(value)
        return True
    return False


def encrypt_db_text(value: str) -> str:
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise EncryptionError("PHI encryption is disabled")
    if settings.phi_key_provider == "aws-kms":
        key_id, wrapped_key, nonce_and_ciphertext = _kms_encrypt(
            value.encode("utf-8"), DB_AAD, "database"
        )
        return "|".join(
            (DB_KMS_PREFIX, _encode(key_id.encode("utf-8")), _encode(wrapped_key), _encode(nonce_and_ciphertext))
        )

    keys, active_key_id = _local_keys_for_new_writes()
    nonce = os.urandom(12)
    ciphertext = AESGCM(keys[active_key_id]).encrypt(
        nonce, value.encode("utf-8"), DB_AAD + b":" + active_key_id.encode("utf-8")
    )
    return f"{DB_LOCAL_PREFIX}|{active_key_id}|{_encode(nonce + ciphertext)}"


def decrypt_db_text(value: str) -> str:
    settings = get_settings()
    if value.startswith(DB_KMS_PREFIX + "|"):
        key_id, wrapped_key, nonce_and_ciphertext = _parse_kms_envelope(value, DB_KMS_PREFIX)
        try:
            return _kms_decrypt(
                key_id, wrapped_key, nonce_and_ciphertext, DB_AAD, "database"
            ).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise EncryptionError("Database plaintext is not valid UTF-8") from exc

    if value.startswith(DB_LOCAL_PREFIX + "|"):
        parts = value.split("|", 2)
        if len(parts) != 3:
            raise EncryptionError("Local database ciphertext envelope is malformed")
        key_id, raw = parts[1], _decode_payload(parts[2])
        if len(raw) < 28:
            raise EncryptionError("Local database ciphertext is truncated")
        keys, _ = _local_keys_for_legacy_reads()
        key = keys.get(key_id)
        if key is None:
            raise EncryptionError(f"Local encryption key {key_id!r} is unavailable")
        try:
            return AESGCM(key).decrypt(
                raw[:12], raw[12:], DB_AAD + b":" + key_id.encode("utf-8")
            ).decode("utf-8")
        except (InvalidTag, UnicodeDecodeError) as exc:
            raise EncryptionError("Local database ciphertext authentication failed") from exc

    if settings.phi_encryption_enabled:
        raise EncryptionError("Plaintext value found in a PHI-protected database column")
    return value


def is_encrypted_object(value: bytes, object_key: str | None = None) -> bool:
    """Validate an object's envelope; authenticate it when its storage key is supplied."""
    if not isinstance(value, bytes):
        return False
    if value.startswith(OBJECT_KMS_PREFIX + b"|") or value.startswith(OBJECT_LOCAL_PREFIX + b"|"):
        if object_key is not None:
            decrypt_object_bytes(value, object_key)
        else:
            if value.startswith(OBJECT_KMS_PREFIX + b"|"):
                _parse_kms_envelope(value, OBJECT_KMS_PREFIX)
            else:
                parts = value.split(b"|", 2)
                if len(parts) != 3 or len(parts[1]) == 0 or len(_decode_payload(parts[2])) < 28:
                    raise EncryptionError("Local object ciphertext envelope is malformed")
        return True
    return False


def encrypt_object_bytes(value: bytes, object_key: str) -> bytes:
    settings = get_settings()
    aad = b"cellforge:object:v1:" + object_key.encode("utf-8")
    if settings.phi_key_provider == "aws-kms":
        key_id, wrapped_key, nonce_and_ciphertext = _kms_encrypt(value, aad, "object")
        return b"|".join(
            (
                OBJECT_KMS_PREFIX,
                _encode(key_id.encode("utf-8")).encode("ascii"),
                _encode(wrapped_key).encode("ascii"),
                _encode(nonce_and_ciphertext).encode("ascii"),
            )
        )
    keys, active_key_id = _local_keys_for_new_writes()
    nonce = os.urandom(12)
    ciphertext = AESGCM(keys[active_key_id]).encrypt(
        nonce, value, aad + b":" + active_key_id.encode("utf-8")
    )
    return (
        OBJECT_LOCAL_PREFIX
        + b"|"
        + active_key_id.encode("ascii")
        + b"|"
        + base64.urlsafe_b64encode(nonce + ciphertext)
    )


def decrypt_object_bytes(value: bytes, object_key: str) -> bytes:
    aad = b"cellforge:object:v1:" + object_key.encode("utf-8")
    if value.startswith(OBJECT_KMS_PREFIX + b"|"):
        key_id, wrapped_key, nonce_and_ciphertext = _parse_kms_envelope(
            value, OBJECT_KMS_PREFIX
        )
        return _kms_decrypt(
            key_id, wrapped_key, nonce_and_ciphertext, aad, "object"
        )

    if value.startswith(OBJECT_LOCAL_PREFIX + b"|"):
        parts = value.split(b"|", 2)
        if len(parts) != 3:
            raise EncryptionError("Local object ciphertext envelope is malformed")
        try:
            key_id = parts[1].decode("ascii")
        except UnicodeDecodeError as exc:
            raise EncryptionError("Local object ciphertext key ID is malformed") from exc
        raw = _decode_payload(parts[2])
        if len(raw) < 28:
            raise EncryptionError("Local object ciphertext is truncated")
        keys, _ = _local_keys_for_legacy_reads()
        key = keys.get(key_id)
        if key is None:
            raise EncryptionError(f"Local encryption key {key_id!r} is unavailable")
        try:
            return AESGCM(key).decrypt(
                raw[:12], raw[12:], aad + b":" + key_id.encode("utf-8")
            )
        except InvalidTag as exc:
            raise EncryptionError("Local object ciphertext authentication failed or object key was changed") from exc

    if get_settings().phi_encryption_enabled:
        raise EncryptionError("Unencrypted legacy object found; run the storage re-encryption migration")
    return value

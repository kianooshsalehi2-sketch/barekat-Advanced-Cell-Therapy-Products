"""Authenticated encryption helpers for PHI at rest.

Ciphertext envelope: cfenc:v1:<key-id>:<nonce>:<ciphertext>
Keys are supplied by the deployment secret manager through PHI_ENCRYPTION_KEYS_JSON.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import secrets
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from barekat_cell_therapy.core.config import get_settings

_ENVELOPE_PREFIX = "cfenc:v1:"
_KEY_ID = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
_NONCE_BYTES = 12
_KEY_BYTES = 32
logger = logging.getLogger(__name__)


class EncryptionConfigurationError(RuntimeError):
    """Raised when an encryption keyring is missing or invalid."""


class EncryptedValueError(RuntimeError):
    """Raised when encrypted data cannot be authenticated or decrypted."""


@lru_cache(maxsize=32)
def _kms_unwrap_data_key(
    encrypted_key_b64: str, kms_key_id: str, region: str, key_id: str
) -> bytes:
    """Unwrap one AES-256 data key using the deployment's AWS KMS identity."""
    try:
        ciphertext_blob = base64.b64decode(encrypted_key_b64, validate=True)
        client = boto3.client("kms", region_name=region)
        try:
            response = client.decrypt(
                CiphertextBlob=ciphertext_blob,
                KeyId=kms_key_id,
                EncryptionContext={
                    "application": "barekat-cell-therapy",
                    "purpose": "phi-encryption",
                    "key_id": key_id,
                },
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code != "InvalidCiphertextException":
                raise
            # Backward compatibility only for wrapped keys created before context
            # binding was introduced. Rewrap these keys using the updated generator.
            logger.warning(
                "legacy_kms_wrapped_phi_key_without_encryption_context",
                extra={"phi_key_id": key_id},
            )
            response = client.decrypt(CiphertextBlob=ciphertext_blob, KeyId=kms_key_id)
        plaintext_key = bytes(response["Plaintext"])
    except Exception as exc:
        raise EncryptionConfigurationError(
            "Unable to unwrap the PHI data key using AWS KMS"
        ) from exc
    if len(plaintext_key) != _KEY_BYTES:
        raise EncryptionConfigurationError(
            "AWS KMS returned a PHI data key with an invalid length"
        )
    return plaintext_key


def _decode_keyring() -> dict[str, bytes]:
    settings = get_settings()
    try:
        raw = json.loads(settings.phi_encryption_keys_json or "{}")
    except (TypeError, ValueError) as exc:
        raise EncryptionConfigurationError("PHI encryption keyring is not valid JSON") from exc
    if not isinstance(raw, dict) or not raw:
        raise EncryptionConfigurationError("PHI encryption keyring is empty")
    keys: dict[str, bytes] = {}
    for key_id, encoded_key in raw.items():
        if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
            raise EncryptionConfigurationError("PHI encryption key ID has an invalid format")
        if not isinstance(encoded_key, str):
            raise EncryptionConfigurationError("PHI encryption key must be Base64 text")
        try:
            key_bytes = base64.b64decode(encoded_key, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise EncryptionConfigurationError("PHI encryption key is not valid Base64") from exc
        provider = getattr(settings, "phi_encryption_key_provider", "env")
        if provider == "aws_kms":
            key = _kms_unwrap_data_key(
                encoded_key,
                settings.phi_encryption_kms_key_id,
                settings.aws_region,
                key_id,
            )
        elif provider == "env":
            key = key_bytes
        else:
            raise EncryptionConfigurationError("Unsupported PHI encryption key provider")
        if len(key) != _KEY_BYTES:
            raise EncryptionConfigurationError("Every PHI data key must be exactly 32 bytes")
        keys[key_id] = key
    active_id = settings.phi_encryption_active_key_id
    if active_id not in keys:
        raise EncryptionConfigurationError("Active PHI encryption key ID is absent from keyring")
    return keys


def validate_keyring() -> dict[str, bytes]:
    """Validate keys without encrypting or emitting any key material."""
    return _decode_keyring()


def encrypt_text(plaintext: str, context: str) -> str:
    """Encrypt text using AES-256-GCM and authenticated column/object context."""
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise EncryptionConfigurationError("PHI encryption is disabled")
    keys = _decode_keyring()
    key_id = settings.phi_encryption_active_key_id
    nonce = secrets.token_bytes(_NONCE_BYTES)
    ciphertext = AESGCM(keys[key_id]).encrypt(
        nonce, plaintext.encode("utf-8"), context.encode("utf-8")
    )
    nonce_text = base64.urlsafe_b64encode(nonce).decode("ascii").rstrip("=")
    ciphertext_text = base64.urlsafe_b64encode(ciphertext).decode("ascii").rstrip("=")
    return f"{_ENVELOPE_PREFIX}{key_id}:{nonce_text}:{ciphertext_text}"


def decrypt_text(envelope: str, context: str) -> str:
    """Decrypt using the envelope's key ID; reject plaintext when encryption is enabled."""
    if not isinstance(envelope, str) or not envelope.startswith(_ENVELOPE_PREFIX):
        raise EncryptedValueError("Expected an authenticated PHI ciphertext envelope")
    parts = envelope.split(":")
    if len(parts) != 5 or parts[0] != "cfenc" or parts[1] != "v1":
        raise EncryptedValueError("Unsupported PHI ciphertext envelope")
    key_id, nonce_text, ciphertext_text = parts[2], parts[3], parts[4]
    if not _KEY_ID.fullmatch(key_id):
        raise EncryptedValueError("Malformed PHI ciphertext key ID")
    try:
        keys = _decode_keyring()
        key = keys[key_id]
        nonce = base64.urlsafe_b64decode(nonce_text + "=" * (-len(nonce_text) % 4))
        ciphertext = base64.urlsafe_b64decode(
            ciphertext_text + "=" * (-len(ciphertext_text) % 4)
        )
        if len(nonce) != _NONCE_BYTES or len(ciphertext) < 16:
            raise ValueError("Invalid nonce or ciphertext length")
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, context.encode("utf-8"))
        return plaintext.decode("utf-8")
    except (KeyError, ValueError, UnicodeError) as exc:
        raise EncryptedValueError("PHI ciphertext authentication or decryption failed") from exc
    except Exception as exc:
        # InvalidTag and other crypto-specific errors must not leak implementation details.
        raise EncryptedValueError("PHI ciphertext authentication or decryption failed") from exc


def encrypt_json(payload: dict | list, context: str) -> bytes:
    return encrypt_text(json.dumps(payload, ensure_ascii=False), context).encode("utf-8")


def decrypt_json(payload: bytes, context: str) -> Any:
    try:
        envelope = payload.decode("utf-8")
    except UnicodeError as exc:
        raise EncryptedValueError("Stored PHI object is not valid UTF-8") from exc
    return json.loads(decrypt_text(envelope, context))


def is_encrypted(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(_ENVELOPE_PREFIX)

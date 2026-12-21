"""Versioned AES-256-GCM encryption for PHI database fields and object payloads."""

from __future__ import annotations

import base64
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from barekat_cell_therapy.core.config import Settings, get_settings

DB_PREFIX = "CFDB1"
OBJECT_PREFIX = b"CFOBJ1"
DB_AAD = b"cellforge:database-field:v1"


class EncryptionError(RuntimeError):
    """Raised when ciphertext cannot be authenticated or plaintext is found in a protected path."""


@lru_cache(maxsize=16)
def _keyring(raw: str, active_key_id: str) -> tuple[dict[str, bytes], str]:
    return Settings.decode_phi_keyring(raw, active_key_id), active_key_id


def _keys() -> tuple[dict[str, bytes], str]:
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise EncryptionError("PHI encryption is disabled")
    return _keyring(settings.phi_encryption_keys, settings.phi_encryption_active_key_id)


def _decode_payload(encoded: bytes | str) -> bytes:
    try:
        return base64.b64decode(encoded, altchars=b"-_", validate=True)
    except (ValueError, TypeError) as exc:
        raise EncryptionError("Ciphertext has invalid base64 encoding") from exc


def is_encrypted_db_text(value: str) -> bool:
    """Return whether a DB text value uses the versioned CellForge ciphertext envelope."""
    return isinstance(value, str) and value.startswith(DB_PREFIX + "|")


def encrypt_db_text(value: str) -> str:
    keys, active_key_id = _keys()
    nonce = os.urandom(12)
    ciphertext = AESGCM(keys[active_key_id]).encrypt(nonce, value.encode("utf-8"), DB_AAD)
    payload = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{DB_PREFIX}|{active_key_id}|{payload}"


def decrypt_db_text(value: str) -> str:
    if not value.startswith(DB_PREFIX + "|"):
        if get_settings().phi_encryption_enabled:
            raise EncryptionError("Plaintext value found in a PHI-protected database column")
        return value

    parts = value.split("|", 2)
    if len(parts) != 3:
        raise EncryptionError("Database ciphertext envelope is malformed")
    key_id, raw = parts[1], _decode_payload(parts[2])
    if len(raw) < 28:
        raise EncryptionError("Database ciphertext is truncated")

    keys, _ = _keys()
    key = keys.get(key_id)
    if key is None:
        raise EncryptionError(f"Encryption key {key_id!r} is unavailable; retain old keys during rotation")
    try:
        return AESGCM(key).decrypt(raw[:12], raw[12:], DB_AAD).decode("utf-8")
    except (InvalidTag, UnicodeDecodeError) as exc:
        raise EncryptionError("Database ciphertext authentication failed") from exc


def is_encrypted_object(value: bytes) -> bool:
    return value.startswith(OBJECT_PREFIX + b"|" )


def encrypt_object_bytes(value: bytes, object_key: str) -> bytes:
    keys, active_key_id = _keys()
    nonce = os.urandom(12)
    aad = b"cellforge:object:v1:" + object_key.encode("utf-8")
    ciphertext = AESGCM(keys[active_key_id]).encrypt(nonce, value, aad)
    payload = base64.urlsafe_b64encode(nonce + ciphertext)
    return OBJECT_PREFIX + b"|" + active_key_id.encode("ascii") + b"|" + payload


def decrypt_object_bytes(value: bytes, object_key: str) -> bytes:
    if not is_encrypted_object(value):
        if get_settings().phi_encryption_enabled:
            raise EncryptionError("Unencrypted legacy object found; run the storage re-encryption migration")
        return value

    parts = value.split(b"|", 2)
    if len(parts) != 3:
        raise EncryptionError("Object ciphertext envelope is malformed")
    try:
        key_id = parts[1].decode("ascii")
    except UnicodeDecodeError as exc:
        raise EncryptionError("Object ciphertext key ID is malformed") from exc
    raw = _decode_payload(parts[2])
    if len(raw) < 28:
        raise EncryptionError("Object ciphertext is truncated")

    keys, _ = _keys()
    key = keys.get(key_id)
    if key is None:
        raise EncryptionError(f"Encryption key {key_id!r} is unavailable; retain old keys during rotation")
    aad = b"cellforge:object:v1:" + object_key.encode("utf-8")
    try:
        return AESGCM(key).decrypt(raw[:12], raw[12:], aad)
    except InvalidTag as exc:
        raise EncryptionError("Object ciphertext authentication failed or object key was changed") from exc

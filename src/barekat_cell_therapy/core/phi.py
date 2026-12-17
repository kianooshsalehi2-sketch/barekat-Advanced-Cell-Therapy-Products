"""Authenticated encryption and blind-index helpers for PHI-bearing fields.

Production keys are fetched from AWS Secrets Manager. Development-only key derivation
exists solely for synthetic/local testing; never use it for real health data.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import boto3
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.types import String, Text, TypeDecorator

from barekat_cell_therapy.core.config import get_settings

_ENVELOPE_PREFIX = "CFPHI1"


@dataclass(frozen=True)
class PhiKeyring:
    active_key_id: str
    keys: dict[str, bytes]
    hmac_key: bytes

    def active_key(self) -> bytes:
        try:
            return self.keys[self.active_key_id]
        except KeyError as exc:
            raise RuntimeError("The active PHI encryption key is missing from the key ring") from exc


def _b64decode(value: str, label: str) -> bytes:
    try:
        padded = value + ("=" * (-len(value) % 4))
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
    except Exception as exc:
        raise ValueError(f"Invalid base64 value for {label}") from exc
    return decoded


def _parse_keyring(payload: str | dict[str, Any]) -> PhiKeyring:
    data = json.loads(payload) if isinstance(payload, str) else payload
    if not isinstance(data, dict):
        raise ValueError("PHI key ring must be a JSON object")
    active = data.get("active_key_id")
    raw_keys = data.get("keys")
    raw_hmac = data.get("hmac_key")
    if not isinstance(active, str) or not active or not isinstance(raw_keys, dict):
        raise ValueError("PHI key ring requires active_key_id and keys")
    keys: dict[str, bytes] = {}
    for key_id, encoded in raw_keys.items():
        if not isinstance(key_id, str) or not isinstance(encoded, str):
            raise ValueError("PHI data keys must be base64 strings keyed by key ID")
        key = _b64decode(encoded, f"key {key_id}")
        if len(key) != 32:
            raise ValueError(f"PHI data key {key_id} must be exactly 256 bits")
        keys[key_id] = key
    if active not in keys:
        raise ValueError("Active PHI key ID is not present in the key ring")
    if not isinstance(raw_hmac, str):
        raise ValueError("PHI key ring requires an independent HMAC key")
    hmac_key = _b64decode(raw_hmac, "HMAC key")
    if len(hmac_key) < 32:
        raise ValueError("PHI HMAC key must be at least 256 bits")
    return PhiKeyring(active_key_id=active, keys=keys, hmac_key=hmac_key)


@lru_cache(maxsize=32)
def _load_keyring(
    app_env: str,
    secret_key: str,
    inline_keyring: str | None,
    secrets_manager_secret_id: str | None,
    aws_region: str,
) -> PhiKeyring:
    if app_env in {"staging", "production"}:
        if not secrets_manager_secret_id:
            raise RuntimeError("Production PHI key material must come from AWS Secrets Manager")
        client = boto3.client("secretsmanager", region_name=aws_region)
        response = client.get_secret_value(SecretId=secrets_manager_secret_id)
        secret_string = response.get("SecretString")
        if not secret_string:
            raise RuntimeError("AWS Secrets Manager PHI key ring secret is empty")
        return _parse_keyring(secret_string)

    if inline_keyring:
        return _parse_keyring(inline_keyring)

    # Development-only deterministic key material for synthetic records and tests.
    # This derives separate data/HMAC keys from the local application secret.
    material = hashlib.sha512(
        b"CellForge-dev-only-PHI-keyring-v1\x00" + secret_key.encode("utf-8")
    ).digest()
    return PhiKeyring(
        active_key_id="development-only",
        keys={"development-only": material[:32]},
        hmac_key=material[32:],
    )


def get_phi_keyring() -> PhiKeyring:
    settings = get_settings()
    return _load_keyring(
        settings.app_env,
        settings.secret_key,
        settings.phi_keyring_json,
        settings.phi_secrets_manager_secret_id,
        settings.s3_region,
    )


def encrypt_value(value: str, context: str) -> str:
    """Encrypt a UTF-8 string using AES-256-GCM and context-bound AAD."""
    if value is None:
        raise TypeError("encrypt_value requires a non-null string")
    keyring = get_phi_keyring()
    nonce = os.urandom(12)
    aad = ("cellforge:phi:v1:" + context).encode("utf-8")
    ciphertext = AESGCM(keyring.active_key()).encrypt(nonce, value.encode("utf-8"), aad)
    envelope = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii").rstrip("=")
    return f"{_ENVELOPE_PREFIX}:{keyring.active_key_id}:{envelope}"


def decrypt_value(envelope: str, context: str) -> str:
    """Decrypt a PHI envelope; plaintext values are rejected, never silently accepted."""
    if not isinstance(envelope, str):
        raise TypeError("decrypt_value requires an encrypted string")
    parts = envelope.split(":", 2)
    if len(parts) != 3 or parts[0] != _ENVELOPE_PREFIX:
        raise ValueError("Plaintext or unsupported value found in an encrypted PHI field")
    key_id, encoded = parts[1], parts[2]
    keyring = get_phi_keyring()
    try:
        key = keyring.keys[key_id]
    except KeyError as exc:
        raise RuntimeError(f"PHI key {key_id!r} is not available for decryption") from exc
    payload = _b64decode(encoded, "ciphertext envelope")
    if len(payload) < 12 + 16:
        raise ValueError("Truncated PHI encryption envelope")
    nonce, ciphertext = payload[:12], payload[12:]
    aad = ("cellforge:phi:v1:" + context).encode("utf-8")
    try:
        plain = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise ValueError("PHI ciphertext authentication failed") from exc
    return plain.decode("utf-8")


def blind_index(value: str, context: str) -> str:
    """Return a deterministic, keyed, non-reversible index for exact-match queries."""
    if not isinstance(value, str) or not value:
        raise ValueError("Blind-index values must be non-empty strings")
    keyring = get_phi_keyring()
    message = ("cellforge:blind-index:v1:" + context + "\x00" + value).encode("utf-8")
    return hmac.new(keyring.hmac_key, message, hashlib.sha256).hexdigest()


class EncryptedText(TypeDecorator[str]):
    """SQLAlchemy string field stored as an authenticated PHI envelope."""

    impl = Text
    cache_ok = True

    def __init__(self, context: str):
        self.context = context
        super().__init__()

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        if value.startswith(_ENVELOPE_PREFIX + ":"):
            decrypt_value(value, self.context)
            return value
        return encrypt_value(value, self.context)

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return decrypt_value(value, self.context)


class EncryptedString(TypeDecorator[str]):
    """Encrypted scalar string field with enough capacity for the ciphertext envelope."""

    impl = String(1024)
    cache_ok = True

    def __init__(self, context: str):
        self.context = context
        super().__init__()

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        if value.startswith(_ENVELOPE_PREFIX + ":"):
            decrypt_value(value, self.context)
            return value
        return encrypt_value(value, self.context)

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return decrypt_value(value, self.context)


class EncryptedJSON(TypeDecorator[Any]):
    """Encrypt a JSON-serializable scalar/object and restore its Python type on read."""

    impl = Text
    cache_ok = True

    def __init__(self, context: str):
        self.context = context
        super().__init__()

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None:
            return None
        serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        return encrypt_value(serialized, self.context)

    def process_result_value(self, value: str | None, dialect) -> Any:
        if value is None:
            return None
        return json.loads(decrypt_value(value, self.context))


def assert_phi_migration_complete(engine: Engine) -> None:
    """Block staging/production unless database and patient-bearing objects are migrated."""
    get_phi_keyring()  # Also verifies that the external secret is retrievable.
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT database_verified_at, objects_verified_at "
                    "FROM phi_encryption_migration_state WHERE id = 1"
                )
            ).first()
    except Exception as exc:
        raise RuntimeError("PHI migration state is missing; non-development startup is blocked") from exc
    if row is None or row[0] is None or row[1] is None:
        raise RuntimeError(
            "PHI database/object migration is not verified; non-development startup is blocked"
        )

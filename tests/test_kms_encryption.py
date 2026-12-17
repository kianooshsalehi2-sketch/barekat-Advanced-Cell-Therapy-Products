"""Tests for AWS KMS envelope-key management."""

import base64
import json
from types import SimpleNamespace

import pytest

from barekat_cell_therapy.core import encryption


def _kms_settings(ciphertext: bytes) -> SimpleNamespace:
    return SimpleNamespace(
        phi_encryption_enabled=True,
        phi_encryption_key_provider="aws_kms",
        phi_encryption_kms_key_id="arn:aws:kms:eu-central-1:123456789012:key/test-key",
        aws_region="eu-central-1",
        phi_encryption_active_key_id="data-key-1",
        phi_encryption_keys_json=json.dumps({
            "data-key-1": base64.b64encode(ciphertext).decode("ascii")
        }),
    )


def test_aws_kms_unwraps_and_caches_data_key_for_aes_gcm(monkeypatch):
    data_key = bytes(range(32))
    encrypted_blob = b"kms-ciphertext-blob"
    calls = []

    class FakeKms:
        def decrypt(self, **kwargs):
            calls.append(kwargs)
            return {"Plaintext": data_key}

    monkeypatch.setattr(
        encryption.boto3, "client",
        lambda service, region_name: FakeKms() if service == "kms" and region_name == "eu-central-1" else None,
    )
    monkeypatch.setattr(encryption, "get_settings", lambda: _kms_settings(encrypted_blob))
    encryption._kms_unwrap_data_key.cache_clear()
    try:
        envelope = encryption.encrypt_text("patient-associated-test-value", "patients.test")
        assert encryption.decrypt_text(envelope, "patients.test") == "patient-associated-test-value"
        assert len(calls) == 1
        assert calls[0]["CiphertextBlob"] == encrypted_blob
        assert calls[0]["KeyId"].endswith("test-key")
    finally:
        encryption._kms_unwrap_data_key.cache_clear()


def test_aws_kms_rejects_unwrapped_data_key_with_wrong_length(monkeypatch):
    class FakeKms:
        def decrypt(self, **kwargs):
            return {"Plaintext": b"short"}

    monkeypatch.setattr(encryption.boto3, "client", lambda *args, **kwargs: FakeKms())
    monkeypatch.setattr(encryption, "get_settings", lambda: _kms_settings(b"kms-ciphertext-blob"))
    encryption._kms_unwrap_data_key.cache_clear()
    try:
        with pytest.raises(encryption.EncryptionConfigurationError, match="invalid length"):
            encryption.validate_keyring()
    finally:
        encryption._kms_unwrap_data_key.cache_clear()

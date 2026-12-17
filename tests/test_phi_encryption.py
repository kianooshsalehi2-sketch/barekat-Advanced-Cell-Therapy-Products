from __future__ import annotations

import base64
import json

import pytest

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.phi import (
    EncryptedJSON,
    EncryptedString,
    EncryptedText,
    _load_keyring,
    blind_index,
    decrypt_value,
    encrypt_value,
)


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _configure_dev(monkeypatch: pytest.MonkeyPatch, secret: str = "cellforge-phi-unit-test-secret-key-32-bytes"):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SECRET_KEY", secret)
    monkeypatch.delenv("PHI_KEYRING_JSON", raising=False)
    get_settings.cache_clear()
    _load_keyring.cache_clear()


def test_aes_gcm_envelope_hides_value_and_requires_matching_context(monkeypatch):
    _configure_dev(monkeypatch)
    plain = "PATIENT-IDENTIFIER-001"

    envelope = encrypt_value(plain, "patients.patient_id")

    assert envelope.startswith("CFPHI1:development-only:")
    assert plain not in envelope
    assert decrypt_value(envelope, "patients.patient_id") == plain
    with pytest.raises(ValueError, match="authentication failed"):
        decrypt_value(envelope, "patients.hla_profile_json")


def test_aes_gcm_rejects_tampered_ciphertext(monkeypatch):
    _configure_dev(monkeypatch)
    envelope = encrypt_value("sensitive-value", "patients.field")
    prefix, key_id, payload = envelope.split(":", 2)
    replacement = "A" if payload[-1] != "A" else "B"

    with pytest.raises(ValueError, match="authentication failed"):
        decrypt_value(f"{prefix}:{key_id}:{payload[:-1]}{replacement}", "patients.field")


def test_blind_index_is_keyed_stable_and_context_separated(monkeypatch):
    _configure_dev(monkeypatch)
    value = "PATIENT-IDENTIFIER-002"

    first = blind_index(value, "patients.patient_id")

    assert len(first) == 64
    assert first == blind_index(value, "patients.patient_id")
    assert first != blind_index(value, "simulations.patient_id")
    assert value not in first


def test_encrypted_sqlalchemy_types_preserve_python_values(monkeypatch):
    _configure_dev(monkeypatch)
    text_type = EncryptedText("patients.hla_profile_json")
    string_type = EncryptedString("patients.patient_id")
    json_type = EncryptedJSON("simulations.response_probability")

    text_envelope = text_type.process_bind_param('[{"allele":"HLA-A*02:01"}]', None)
    string_envelope = string_type.process_bind_param("PATIENT-003", None)
    number_envelope = json_type.process_bind_param(0.75, None)
    boolean_envelope = EncryptedJSON("simulations.predicted_response").process_bind_param(True, None)

    assert text_type.process_result_value(text_envelope, None) == '[{"allele":"HLA-A*02:01"}]'
    assert string_type.process_result_value(string_envelope, None) == "PATIENT-003"
    assert json_type.process_result_value(number_envelope, None) == 0.75
    assert EncryptedJSON("simulations.predicted_response").process_result_value(boolean_envelope, None) is True


def test_key_rotation_keeps_old_ciphertexts_decryptable(monkeypatch):
    _configure_dev(monkeypatch)
    key1 = bytes(range(32))
    key2 = bytes(reversed(range(32)))
    hmac_key = b"H" * 32
    old_ring = {
        "active_key_id": "key-1",
        "keys": {"key-1": _encode(key1)},
        "hmac_key": _encode(hmac_key),
    }
    monkeypatch.setenv("PHI_KEYRING_JSON", json.dumps(old_ring))
    get_settings.cache_clear()
    _load_keyring.cache_clear()
    old_ciphertext = encrypt_value("rotation-check", "patient.test")
    old_index = blind_index("stable", "patient.test")

    rotated_ring = {
        "active_key_id": "key-2",
        "keys": {"key-1": _encode(key1), "key-2": _encode(key2)},
        "hmac_key": _encode(hmac_key),
    }
    monkeypatch.setenv("PHI_KEYRING_JSON", json.dumps(rotated_ring))
    get_settings.cache_clear()
    _load_keyring.cache_clear()

    new_ciphertext = encrypt_value("rotation-check-2", "patient.test")

    assert decrypt_value(old_ciphertext, "patient.test") == "rotation-check"
    assert new_ciphertext.startswith("CFPHI1:key-2:")
    assert decrypt_value(new_ciphertext, "patient.test") == "rotation-check-2"
    assert blind_index("stable", "patient.test") == old_index


def test_legacy_phi_object_migration_is_idempotent(monkeypatch):
    _configure_dev(monkeypatch)
    from scripts.migrate_phi_object_storage import migrate_objects

    class MemoryStorage:
        bucket = "cellforge-test"

        def __init__(self):
            self.data = {
                "projects/PRJ_TEST/profiles/opaque.json": json.dumps(
                    {"patient_id": "DEMO_PATIENT_99", "hla": ["HLA-A*02:01"]}
                ).encode("utf-8")
            }

        @staticmethod
        def _validate_object_key(key):
            if not isinstance(key, str) or not key or ".." in key.split("/"):
                raise ValueError("Invalid object key")
            return key

        def download_bytes(self, key):
            return self.data[key]

        def upload_bytes(self, data, key, content_type="application/octet-stream"):
            self.data[key] = data
            return f"memory://{self.bucket}/{key}"

    storage = MemoryStorage()
    key = "projects/PRJ_TEST/profiles/opaque.json"

    first = migrate_objects(storage, [key])
    second = migrate_objects(storage, [key])

    stored = storage.data[key].decode("utf-8")
    assert first["object_count"] == 1
    assert first["status_counts"] == {"encrypted_and_readback_verified": 1}
    assert second["status_counts"] == {"already_encrypted_verified": 1}
    assert stored.startswith("CFPHI1:")
    assert "DEMO_PATIENT_99" not in stored
    recovered = json.loads(decrypt_value(stored, f"object:{storage.bucket}:{key}"))
    assert recovered["patient_id"] == "DEMO_PATIENT_99"


def test_non_development_phi_startup_requires_both_migration_markers(monkeypatch):
    _configure_dev(monkeypatch)
    from sqlalchemy import create_engine, text
    from barekat_cell_therapy.core.phi import assert_phi_migration_complete

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE phi_encryption_migration_state ("
            "id INTEGER PRIMARY KEY, database_verified_at TEXT, objects_verified_at TEXT)"
        ))
        connection.execute(text(
            "INSERT INTO phi_encryption_migration_state "
            "(id, database_verified_at, objects_verified_at) VALUES (1, 'done', NULL)"
        ))

    with pytest.raises(RuntimeError, match="not verified"):
        assert_phi_migration_complete(engine)

    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE phi_encryption_migration_state SET objects_verified_at = 'done' WHERE id = 1"
        ))
    assert_phi_migration_complete(engine)
    engine.dispose()


def test_legacy_phi_object_migration_is_idempotent(monkeypatch):
    _configure_dev(monkeypatch)
    from scripts.migrate_phi_object_storage import migrate_objects

    class MemoryStorage:
        bucket = "cellforge-test"

        def __init__(self):
            self.data = {
                "projects/PRJ_TEST/profiles/opaque.json": json.dumps(
                    {"patient_id": "DEMO_PATIENT_99", "hla": ["HLA-A*02:01"]}
                ).encode("utf-8")
            }

        @staticmethod
        def _validate_object_key(key):
            if not isinstance(key, str) or not key or ".." in key.split("/"):
                raise ValueError("Invalid object key")
            return key

        def download_bytes(self, key):
            return self.data[key]

        def upload_bytes(self, data, key, content_type="application/octet-stream"):
            self.data[key] = data
            return f"memory://{self.bucket}/{key}"

    storage = MemoryStorage()
    key = "projects/PRJ_TEST/profiles/opaque.json"

    first = migrate_objects(storage, [key])
    second = migrate_objects(storage, [key])

    stored = storage.data[key].decode("utf-8")
    assert first["object_count"] == 1
    assert first["status_counts"] == {"encrypted_and_readback_verified": 1}
    assert second["status_counts"] == {"already_encrypted_verified": 1}
    assert stored.startswith("CFPHI1:")
    assert "DEMO_PATIENT_99" not in stored
    recovered = json.loads(decrypt_value(stored, f"object:{storage.bucket}:{key}"))
    assert recovered["patient_id"] == "DEMO_PATIENT_99"


def test_non_development_phi_startup_requires_both_migration_markers(monkeypatch):
    _configure_dev(monkeypatch)
    from sqlalchemy import create_engine, text
    from barekat_cell_therapy.core.phi import assert_phi_migration_complete

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE phi_encryption_migration_state ("
            "id INTEGER PRIMARY KEY, database_verified_at TEXT, objects_verified_at TEXT)"
        ))
        connection.execute(text(
            "INSERT INTO phi_encryption_migration_state "
            "(id, database_verified_at, objects_verified_at) VALUES (1, 'done', NULL)"
        ))

    with pytest.raises(RuntimeError, match="not verified"):
        assert_phi_migration_complete(engine)

    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE phi_encryption_migration_state SET objects_verified_at = 'done' WHERE id = 1"
        ))
    assert_phi_migration_complete(engine)
    engine.dispose()

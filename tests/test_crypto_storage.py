"""Tests for PHI encryption and hardened object storage."""

from pathlib import Path

import pytest

from barekat_cell_therapy.core.crypto import (
    EncryptionError,
    decrypt_db_text,
    decrypt_object_bytes,
    encrypt_db_text,
    encrypt_object_bytes,
    is_encrypted_db_text,
)
from barekat_cell_therapy.core.encrypted import EncryptedText
from barekat_cell_therapy.core.storage import StorageError, StorageService, validate_object_key


def test_database_encryption_roundtrip_and_authentication():
    plaintext = '{"hla":[{"allele":"HLA-A*02:01","copies":1}]}'
    ciphertext = encrypt_db_text(plaintext)

    assert is_encrypted_db_text(ciphertext)
    assert not is_encrypted_db_text(plaintext)
    assert ciphertext.startswith("CFDB1|test-v1|")
    assert plaintext not in ciphertext
    assert decrypt_db_text(ciphertext) == plaintext

    prefix, key_id, payload = ciphertext.split("|")
    damaged = ("A" if payload[0] != "A" else "B") + payload[1:]
    with pytest.raises(EncryptionError):
        decrypt_db_text(f"{prefix}|{key_id}|{damaged}")


def test_database_plaintext_is_rejected_when_phi_encryption_is_enabled():
    with pytest.raises(EncryptionError, match="Plaintext value"):
        decrypt_db_text('{"patient_id":"PSEUDO_001"}')


def test_object_encryption_is_bound_to_object_key():
    plaintext = b'{"patient_id":"PSEUDO_001","antigen":"CD19"}'
    ciphertext = encrypt_object_bytes(plaintext, "profiles/PSEUDO_001.json")

    assert ciphertext.startswith(b"CFOBJ1|test-v1|")
    assert plaintext not in ciphertext
    assert decrypt_object_bytes(ciphertext, "profiles/PSEUDO_001.json") == plaintext
    with pytest.raises(EncryptionError):
        decrypt_object_bytes(ciphertext, "profiles/PSEUDO_002.json")


@pytest.mark.parametrize(
    "key",
    [
        "../outside.json",
        "profiles/../../outside.json",
        "/absolute/path.json",
        r"profiles\\..\\outside.json",
        "C:/Windows/win.ini",
        "profiles/\\x00bad.json",
        "",
    ],
)
def test_storage_rejects_traversal_and_invalid_object_keys(key):
    with pytest.raises(ValueError):
        validate_object_key(key)


def test_local_storage_encrypts_and_decrypts_json(tmp_path: Path):
    storage = StorageService()
    storage.local_only = True
    storage.local_dir = tmp_path

    key = "profiles/PSEUDO_003.json"
    location = storage.upload_json(
        {"patient_id": "PSEUDO_003", "hla": ["HLA-A*02:01"]}, key
    )
    stored = Path(location).read_bytes()

    assert stored.startswith(b"CFOBJ1|")
    assert b"HLA-A*02:01" not in stored
    assert storage.download_json(key) == {
        "patient_id": "PSEUDO_003",
        "hla": ["HLA-A*02:01"],
    }


def test_local_storage_rejects_legacy_plaintext_when_encryption_is_enabled(tmp_path: Path):
    storage = StorageService()
    storage.local_only = True
    storage.local_dir = tmp_path
    path = storage._local_path("profiles/legacy.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"legacy":"plaintext"}', encoding="utf-8")

    with pytest.raises(EncryptionError, match="Unencrypted legacy object"):
        storage.download_bytes("profiles/legacy.json")


def test_local_storage_fails_closed_on_symlink_escape(tmp_path: Path):
    storage = StorageService()
    storage.local_only = True
    storage.local_dir = tmp_path / "storage"
    storage.local_dir.mkdir()
    external = tmp_path / "outside"
    external.mkdir()
    link = storage.local_dir / "profiles"
    try:
        link.symlink_to(external, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is not permitted in this environment")

    with pytest.raises(ValueError, match="outside"):
        storage._write_local(b"secret", "profiles/leak.json")


def test_s3_failure_does_not_fall_back_to_local_disk(tmp_path: Path):
    class BrokenS3Client:
        def head_bucket(self, **kwargs):
            return {}

        def upload_fileobj(self, *args, **kwargs):
            raise OSError("simulated S3 outage")

    storage = StorageService()
    storage.local_only = False
    storage.local_dir = tmp_path
    storage.client = BrokenS3Client()

    with pytest.raises(StorageError, match="local fallback is disabled"):
        storage.upload_bytes(b"sensitive-payload", "profiles/PSEUDO_004.json")

    assert not (tmp_path / "profiles" / "PSEUDO_004.json").exists()


def test_encrypted_text_type_always_encrypts_new_values_even_if_they_look_like_envelopes():
    value = "CFDB1|attacker-controlled|not-a-valid-ciphertext"
    stored = EncryptedText().process_bind_param(value, None)

    assert stored != value
    assert stored.startswith("CFDB1|test-v1|")
    assert decrypt_db_text(stored) == value

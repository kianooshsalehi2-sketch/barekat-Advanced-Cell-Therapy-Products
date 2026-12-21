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



def test_aws_kms_envelope_encryption_uses_mocked_kms_and_authenticates_context(monkeypatch):
    from types import SimpleNamespace

    from barekat_cell_therapy.core import crypto

    data_key = b"K" * 32
    canonical_key_id = "arn:aws:kms:us-east-1:111122223333:key/test-key"
    generated = []
    decrypted = []

    class FakeKms:
        def generate_data_key(self, **kwargs):
            generated.append(kwargs)
            purpose = kwargs["EncryptionContext"]["Purpose"]
            return {
                "Plaintext": data_key,
                "CiphertextBlob": b"wrapped-" + purpose.encode("ascii"),
                "KeyId": canonical_key_id,
            }

        def decrypt(self, **kwargs):
            decrypted.append(kwargs)
            return {"Plaintext": data_key, "KeyId": canonical_key_id}

    fake = FakeKms()
    monkeypatch.setattr(
        crypto,
        "get_settings",
        lambda: SimpleNamespace(
            phi_encryption_enabled=True,
            phi_key_provider="aws-kms",
            phi_kms_key_id="alias/cellforge-test",
            phi_kms_region="us-east-1",
            phi_encryption_keys="{}",
            phi_encryption_active_key_id="v1",
        ),
    )
    monkeypatch.setattr(crypto, "_kms_client", lambda region: fake)
    crypto.clear_kms_key_caches()

    try:
        db_plaintext = '{"patient":"TEST_ONLY","hla":["HLA-A*02:01"]}'
        db_ciphertext = crypto.encrypt_db_text(db_plaintext)
        assert db_ciphertext.startswith("CFDB2|")
        assert db_plaintext not in db_ciphertext
        assert crypto.decrypt_db_text(db_ciphertext) == db_plaintext
        assert crypto.is_encrypted_db_text(db_ciphertext)

        object_plaintext = b'{"patient":"TEST_ONLY","antigen":"CD19"}'
        object_key = "profiles/opaque-test-key.json"
        object_ciphertext = crypto.encrypt_object_bytes(object_plaintext, object_key)
        assert object_ciphertext.startswith(b"CFOBJ2|")
        assert object_plaintext not in object_ciphertext
        assert crypto.decrypt_object_bytes(object_ciphertext, object_key) == object_plaintext
        with pytest.raises(EncryptionError):
            crypto.decrypt_object_bytes(object_ciphertext, "profiles/wrong-object-key.json")

        assert len(generated) == 2
        assert {entry["KeySpec"] for entry in generated} == {"AES_256"}
        assert {entry["EncryptionContext"]["Application"] for entry in generated} == {"CellForge"}
        assert {entry["EncryptionContext"]["Purpose"] for entry in generated} == {
            "PHI-Database-Field",
            "PHI-Object-Storage",
        }
        assert len(decrypted) == 2
        assert all(
            "patient" not in str(entry["EncryptionContext"]).lower()
            for entry in decrypted
        )
    finally:
        crypto.clear_kms_key_caches()


def test_kms_provider_reads_and_rewraps_legacy_local_ciphertext(monkeypatch):
    import base64
    from types import SimpleNamespace

    from barekat_cell_therapy.core import crypto

    legacy_key = b"L" * 32
    legacy_keyring = '{"legacy-v1":"' + base64.b64encode(legacy_key).decode("ascii") + '"}'
    local_settings = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_key_provider="local",
        phi_encryption_keys=legacy_keyring,
        phi_encryption_active_key_id="legacy-v1",
    )
    monkeypatch.setattr(crypto, "get_settings", lambda: local_settings)
    legacy_db_text = crypto.encrypt_db_text('{"legacy":"patient"}')
    legacy_object_key = "profiles/legacy-opaque.json"
    legacy_object = crypto.encrypt_object_bytes(b'{"legacy":"object"}', legacy_object_key)

    kms_key = b"M" * 32
    kms_arn = "arn:aws:kms:us-east-1:111122223333:key/cellforge-test"
    wrapped_values = {}

    class FakeKms:
        def generate_data_key(self, **kwargs):
            purpose = kwargs["EncryptionContext"]["Purpose"]
            wrapped = ("wrapped-" + purpose).encode("ascii")
            wrapped_values[wrapped] = kms_key
            return {"Plaintext": kms_key, "CiphertextBlob": wrapped, "KeyId": kms_arn}

        def decrypt(self, **kwargs):
            assert kwargs["EncryptionContext"]["Application"] == "CellForge"
            return {"Plaintext": wrapped_values[kwargs["CiphertextBlob"]], "KeyId": kms_arn}

    fake = FakeKms()
    monkeypatch.setattr(crypto, "_kms_client", lambda region: fake)
    kms_settings = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_key_provider="aws-kms",
        phi_encryption_keys="{}",
        phi_encryption_active_key_id="v1",
        phi_legacy_local_keys=legacy_keyring,
        phi_legacy_local_active_key_id="legacy-v1",
        phi_kms_key_id="alias/cellforge-test",
        phi_kms_region="us-east-1",
    )
    monkeypatch.setattr(crypto, "get_settings", lambda: kms_settings)
    crypto.clear_kms_key_caches()

    try:
        assert crypto.decrypt_db_text(legacy_db_text) == '{"legacy":"patient"}'
        assert crypto.decrypt_object_bytes(legacy_object, legacy_object_key) == b'{"legacy":"object"}'

        rewrapped_db = crypto.encrypt_db_text(crypto.decrypt_db_text(legacy_db_text))
        rewrapped_object = crypto.encrypt_object_bytes(
            crypto.decrypt_object_bytes(legacy_object, legacy_object_key),
            legacy_object_key,
        )
        assert rewrapped_db.startswith("CFDB2|")
        assert rewrapped_object.startswith(b"CFOBJ2|")
        assert crypto.decrypt_db_text(rewrapped_db) == '{"legacy":"patient"}'
        assert crypto.decrypt_object_bytes(rewrapped_object, legacy_object_key) == b'{"legacy":"object"}'
    finally:
        crypto.clear_kms_key_caches()


def test_spoofed_database_ciphertext_prefix_is_not_accepted_as_encrypted():
    spoofed = "CFDB1|attacker-controlled|not-valid-base64-or-authenticated"
    with pytest.raises(EncryptionError):
        is_encrypted_db_text(spoofed)



def test_opaque_object_names_are_deterministic_and_do_not_expose_record_identifiers():
    storage = StorageService()
    patient_id = "PATIENT-VERY-SENSITIVE-2026"
    design_id = "DESIGN-SECRET-001"
    simulation_id = "SIMULATION-SECRET-001"

    keys = [
        storage.profile_key(patient_id),
        storage.car_design_key(design_id),
        storage.protocol_key(patient_id, design_id),
        storage.simulation_key(simulation_id),
    ]

    assert keys[0] == storage.profile_key(patient_id)
    assert keys[1] == storage.car_design_key(design_id)
    assert keys[2] == storage.protocol_key(patient_id, design_id)
    assert keys[3] == storage.simulation_key(simulation_id)

    for key in keys:
        digest = key.rsplit("/", 1)[-1].split(".", 1)[0]
        assert len(digest) == 64
        assert digest == digest.lower()
        assert patient_id not in key
        assert design_id not in key
        assert simulation_id not in key

    assert keys[0] != storage.profile_key("PATIENT-OTHER")
    assert keys[2] != storage.protocol_key("PATIENT-OTHER", design_id)



def test_delete_object_removes_local_object_idempotently(tmp_path: Path):
    storage = StorageService()
    storage.local_only = True
    storage.local_dir = tmp_path
    key = "profiles/transaction-cleanup-test.json"

    location = storage.upload_json({"test": True}, key)
    assert Path(location).is_file()

    storage.delete_object(key)
    storage.delete_object(key)

    assert not Path(location).exists()

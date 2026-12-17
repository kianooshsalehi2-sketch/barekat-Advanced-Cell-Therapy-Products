"""Synthetic-only tests for envelope encryption, KMS policy checks and fail-closed paths."""

from __future__ import annotations

import base64
import json
import os
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from barekat_cell_therapy.core import phi_encryption as phi
from barekat_cell_therapy.core import storage as storage_module
from barekat_cell_therapy import schemas
from barekat_cell_therapy.models.patient import Patient
from barekat_cell_therapy.models import user as _user_models  # noqa: F401
from barekat_cell_therapy.core.database import Base


class FakeKms:
    """In-memory KMS double; it never contacts AWS or handles real patient data."""

    def __init__(self) -> None:
        self._keys: dict[bytes, tuple[bytes, dict[str, str]]] = {}

    def generate_data_key(self, **kwargs):
        key = os.urandom(32)
        wrapped = uuid.uuid4().bytes
        self._keys[wrapped] = (key, dict(kwargs["EncryptionContext"]))
        return {"Plaintext": key, "CiphertextBlob": wrapped, "KeyId": kwargs["KeyId"]}

    def decrypt(self, **kwargs):
        key, context = self._keys[kwargs["CiphertextBlob"]]
        if dict(kwargs["EncryptionContext"]) != context:
            raise ValueError("Encryption context mismatch")
        return {"Plaintext": key, "KeyId": "arn:aws:kms:unit-test:key/fake"}

    def re_encrypt(self, **kwargs):
        key, context = self._keys[kwargs["CiphertextBlob"]]
        if dict(kwargs["SourceEncryptionContext"]) != context:
            raise ValueError("Source context mismatch")
        if dict(kwargs["DestinationEncryptionContext"]) != context:
            raise ValueError("Destination context mismatch")
        return {"CiphertextBlob": kwargs["CiphertextBlob"], "KeyId": kwargs["DestinationKeyId"]}

    def describe_key(self, **kwargs):
        return {
            "KeyMetadata": {
                "KeyId": kwargs["KeyId"],
                "KeyState": "Enabled",
                "KeyManager": "CUSTOMER",
                "KeyUsage": "ENCRYPT_DECRYPT",
                "KeySpec": "SYMMETRIC_DEFAULT",
            }
        }

    def get_key_rotation_status(self, **kwargs):
        return {"KeyRotationEnabled": True}


def make_cipher() -> phi.KmsEnvelopeCipher:
    return phi.KmsEnvelopeCipher("alias/cellforge-test", "us-east-1", kms_client=FakeKms())


def test_aes_gcm_envelope_round_trip_and_object_context_hashing():
    cipher = make_cipher()
    payload = {"hla": [{"allele": "HLA-A*02:01"}], "antigen": "CD19"}
    envelope = cipher.encrypt_value(payload, "patients.hla_profile_json")
    assert envelope.startswith(phi.ENVELOPE_PREFIX)
    assert cipher.decrypt_value(envelope, "patients.hla_profile_json") == payload

    object_envelope = cipher.encrypt_bytes(b"synthetic object", "storage:profiles/123.json")
    assert cipher.decrypt_bytes(object_envelope, "storage:profiles/123.json") == b"synthetic object"
    assert "profiles/123.json" not in str(cipher._context("storage:profiles/123.json"))
    assert len(cipher._context("storage:profiles/123.json")["object_key_sha256"]) == 64


def test_ciphertext_is_bound_to_field_and_object_key():
    cipher = make_cipher()
    envelope = cipher.encrypt_value("synthetic HLA", "patients.hla_profile_json")
    with pytest.raises(RuntimeError, match="PHI decryption failed"):
        cipher.decrypt_value(envelope, "patients.antigen_expression_json")

    object_envelope = cipher.encrypt_bytes(b"x", "storage:profiles/one.json")
    with pytest.raises(RuntimeError, match="PHI decryption failed"):
        cipher.decrypt_bytes(object_envelope, "storage:profiles/two.json")


def test_modified_ciphertext_fails_authentication():
    cipher = make_cipher()
    envelope = cipher.encrypt_bytes(b"synthetic clinical payload", "simulations.explanation_json")
    payload = json.loads(base64.urlsafe_b64decode(envelope[len(phi.ENVELOPE_PREFIX) :]))
    ciphertext = bytearray(base64.urlsafe_b64decode(payload["ct"]))
    ciphertext[0] ^= 0x01
    payload["ct"] = base64.urlsafe_b64encode(ciphertext).decode("ascii")
    tampered = phi.ENVELOPE_PREFIX + base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    with pytest.raises(RuntimeError, match="PHI decryption failed"):
        cipher.decrypt_bytes(tampered, "simulations.explanation_json")


def test_rewrap_preserves_ciphertext_and_managed_key_policy_check():
    cipher = make_cipher()
    envelope = cipher.encrypt_value({"result": 0.8}, "simulations.response_probability")
    rewrapped = cipher.rewrap_envelope(envelope, "simulations.response_probability")
    assert cipher.decrypt_value(rewrapped, "simulations.response_probability") == {"result": 0.8}
    status = cipher.verify_managed_key()
    assert status["key_manager"] == "CUSTOMER"
    assert status["rotation_enabled"] == "true"


def test_encrypted_value_typed_round_trip_and_no_plaintext_fallback(monkeypatch):
    settings = SimpleNamespace(phi_encryption_enabled=True)
    cipher = make_cipher()
    monkeypatch.setattr(phi, "get_settings", lambda: settings)
    monkeypatch.setattr(phi, "get_phi_cipher", lambda: cipher)

    column = phi.EncryptedValue("simulations.response_probability", "float")
    stored = column.process_bind_param(0.735, None)
    assert isinstance(stored, str) and stored.startswith(phi.ENVELOPE_PREFIX)
    assert column.process_result_value(stored, None) == pytest.approx(0.735)

    with pytest.raises(RuntimeError, match="Unencrypted PHI detected"):
        column.process_result_value("0.735", None)

    settings.phi_encryption_enabled = False
    with pytest.raises(RuntimeError, match="PHI_ENCRYPTION_ENABLED is false"):
        column.process_result_value(stored, None)
    assert column.process_result_value("0.735", None) == pytest.approx(0.735)


def test_local_storage_encrypts_and_refuses_plaintext_when_enabled(tmp_path, monkeypatch):
    settings = SimpleNamespace(
        phi_encryption_enabled=True,
        storage_backend="local",
        local_storage_dir=str(tmp_path),
        s3_bucket="cellforge-test",
        s3_endpoint="http://localhost:9000",
        s3_access_key="",
        s3_secret_key="",
        s3_region="us-east-1",
    )
    cipher = make_cipher()
    monkeypatch.setattr(storage_module, "get_settings", lambda: settings)
    monkeypatch.setattr(storage_module, "get_phi_cipher", lambda: cipher)
    monkeypatch.setattr(phi, "get_settings", lambda: settings)
    monkeypatch.setattr(phi, "get_phi_cipher", lambda: cipher)
    service = storage_module.StorageService()

    key = "profiles/synthetic-123.json"
    service.upload_bytes(b'{"synthetic":true}', key, "application/json")
    stored = (tmp_path / key).read_bytes()
    assert stored.startswith(phi.ENVELOPE_PREFIX.encode("ascii"))
    assert service.download_bytes(key) == b'{"synthetic":true}'

    plaintext_key = "profiles/legacy-plaintext.json"
    destination = tmp_path / plaintext_key
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b'{"legacy":"plaintext"}')
    with pytest.raises(RuntimeError, match="Unencrypted PHI object"):
        service.download_bytes(plaintext_key)
    with pytest.raises(RuntimeError, match="Unencrypted PHI object found"):
        phi.verify_storage_phi_encryption()


def test_database_phi_inventory_rejects_plaintext_and_accepts_envelopes(tmp_path, monkeypatch):
    db_path = tmp_path / "phi-test.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    settings = SimpleNamespace(phi_encryption_enabled=False)
    monkeypatch.setattr(phi, "get_settings", lambda: settings)
    with Session(engine) as session:
        session.add(
            Patient(
                patient_id="synthetic-test-patient",
                status="registered",
                hla_profile_json='[{"allele":"HLA-A*02:01","copies":1}]',
                antigen_expression_json='[{"antigen":"CD19","expression_pct":60}]',
                best_target_antigen="CD19",
            )
        )
        session.commit()
    with pytest.raises(RuntimeError, match="Plaintext PHI remains"):
        phi.verify_database_phi_encryption(engine)

    settings.phi_encryption_enabled = True
    cipher = make_cipher()
    monkeypatch.setattr(phi, "get_phi_cipher", lambda: cipher)
    with engine.begin() as connection:
        row = connection.execute(text('SELECT id, hla_profile_json, antigen_expression_json, best_target_antigen FROM patients')).one()
        connection.execute(
            text('UPDATE patients SET hla_profile_json=:a, antigen_expression_json=:b, best_target_antigen=:c WHERE id=:id'),
            {
                "a": cipher.encrypt_value(row.hla_profile_json, "patients.hla_profile_json"),
                "b": cipher.encrypt_value(row.antigen_expression_json, "patients.antigen_expression_json"),
                "c": cipher.encrypt_value(row.best_target_antigen, "patients.best_target_antigen"),
                "id": row.id,
            },
        )
    result = phi.verify_database_phi_encryption(engine)
    assert result["encrypted_field_values"] == 3
    engine.dispose()


def test_production_patient_identifier_schema_requires_random_uuid(monkeypatch):
    monkeypatch.setattr(
        schemas,
        "get_settings",
        lambda: SimpleNamespace(app_env="production"),
    )
    patient_id = str(uuid.uuid4())
    payload = schemas.PatientCreate(patient_id=patient_id)
    assert payload.patient_id == patient_id
    with pytest.raises(ValueError, match="opaque UUID pseudonym"):
        schemas.PatientCreate(patient_id="MRN-12345")


def test_production_patient_pseudonym_inventory_checks_database_audit_and_paths(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "pseudonym-test.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    settings = SimpleNamespace(
        storage_backend="local",
        local_storage_dir=str(tmp_path / "uploads"),
    )
    monkeypatch.setattr(phi, "get_settings", lambda: settings)

    patient_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(
            Patient(
                patient_id=patient_id,
                status="registered",
                hla_profile_json=None,
                antigen_expression_json=None,
                best_target_antigen=None,
            )
        )
        session.add(
            _user_models.AuditLog(
                action="patient.create",
                resource_type="patient",
                resource_id=patient_id,
                detail_json=None,
            )
        )
        session.commit()

    valid = phi.verify_patient_pseudonyms(engine)
    assert valid["patient_pseudonyms_verified"] == 2

    profile_dir = tmp_path / "uploads" / "profiles"
    profile_dir.mkdir(parents=True)
    (profile_dir / "MRN-12345.json").write_bytes(b"synthetic-only")
    with pytest.raises(RuntimeError, match="storage object"):
        phi.verify_patient_pseudonyms(engine)
    (profile_dir / "MRN-12345.json").unlink()

    with Session(engine) as session:
        session.add(
            Patient(
                patient_id="MRN-67890",
                status="registered",
            )
        )
        session.commit()
    with pytest.raises(RuntimeError, match="Non-pseudonymous patient identifier"):
        phi.verify_patient_pseudonyms(engine)
    engine.dispose()


def test_orm_patient_and_audit_phi_encrypt_on_write_and_decrypt_on_read(tmp_path, monkeypatch):
    db_path = tmp_path / "orm-encrypted-phi.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    settings = SimpleNamespace(phi_encryption_enabled=True)
    cipher = make_cipher()
    monkeypatch.setattr(phi, "get_settings", lambda: settings)
    monkeypatch.setattr(phi, "get_phi_cipher", lambda: cipher)

    patient_id = str(uuid.uuid4())
    hla = '[{"allele":"HLA-A*02:01","copies":1}]'
    detail = '{"clinical_outcome":"synthetic responder"}'
    with Session(engine) as session:
        patient = Patient(
            patient_id=patient_id,
            status="profiled",
            hla_profile_json=hla,
            antigen_expression_json='[{"antigen":"CD19","expression_pct":80}]',
            best_target_antigen="CD19",
        )
        audit = _user_models.AuditLog(
            action="simulation.run",
            resource_type="simulation",
            resource_id="SIM_SYNTHETIC_001",
            detail_json=detail,
        )
        session.add_all([patient, audit])
        session.commit()
        loaded = session.query(Patient).filter_by(patient_id=patient_id).one()
        loaded_audit = session.query(_user_models.AuditLog).filter_by(action="simulation.run").one()
        assert loaded.hla_profile_json == hla
        assert loaded.best_target_antigen == "CD19"
        assert loaded_audit.detail_json == detail

    with engine.connect() as connection:
        stored_hla = connection.execute(
            text("SELECT hla_profile_json FROM patients WHERE patient_id=:patient_id"),
            {"patient_id": patient_id},
        ).scalar_one()
        stored_audit = connection.execute(
            text("SELECT detail_json FROM audit_logs WHERE action='simulation.run'")
        ).scalar_one()
    assert stored_hla.startswith(phi.ENVELOPE_PREFIX)
    assert hla not in stored_hla
    assert stored_audit.startswith(phi.ENVELOPE_PREFIX)
    assert detail not in stored_audit
    engine.dispose()


def test_kms_policy_fails_closed_for_unrotated_or_aws_managed_key():
    cipher = make_cipher()
    cipher.client.get_key_rotation_status = lambda **kwargs: {"KeyRotationEnabled": False}
    with pytest.raises(RuntimeError, match="automatic key-material rotation"):
        cipher.verify_managed_key()

    cipher = make_cipher()
    original_describe = cipher.client.describe_key
    def aws_managed_key(**kwargs):
        result = original_describe(**kwargs)
        result["KeyMetadata"]["KeyManager"] = "AWS"
        return result
    cipher.client.describe_key = aws_managed_key
    with pytest.raises(RuntimeError, match="KeyManager must be CUSTOMER"):
        cipher.verify_managed_key()

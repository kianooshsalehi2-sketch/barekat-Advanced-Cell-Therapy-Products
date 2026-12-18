"""PHI encryption, authenticated context binding, storage and key rotation tests."""
from __future__ import annotations

import base64
import json
import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, select, text

from barekat_cell_therapy.core import encryption
from barekat_cell_therapy.core.encryption import (
    EncryptedValueError,
    EncryptionConfigurationError,
    decrypt_text,
    encrypt_text,
)
from barekat_cell_therapy.models.encrypted_types import (
    EncryptedBoolean,
    EncryptedFloat,
    EncryptedInteger,
    EncryptedText,
)


def _settings(keys: dict[str, bytes], active: str, enabled: bool = True):
    import json

    return SimpleNamespace(
        phi_encryption_enabled=enabled,
        phi_encryption_active_key_id=active,
        phi_encryption_keys_json=json.dumps(
            {key_id: base64.b64encode(key).decode("ascii") for key_id, key in keys.items()}
        ),
    )


def test_aes_gcm_encrypts_and_authenticates_context(monkeypatch):
    cfg = _settings({"key-a": bytes(range(32))}, "key-a")
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)

    envelope = encrypt_text("patient-linked data", "patients.hla_profile_json")
    assert envelope.startswith("cfenc:v1:key-a:")
    assert "patient-linked data" not in envelope
    assert decrypt_text(envelope, "patients.hla_profile_json") == "patient-linked data"

    with pytest.raises(EncryptedValueError):
        decrypt_text(envelope, "patients.antigen_expression_json")

    parts = envelope.split(":")
    replacement = "A" if parts[4][0] != "A" else "B"
    corrupted = ":".join(parts[:4] + [replacement + parts[4][1:]])
    with pytest.raises(EncryptedValueError):
        decrypt_text(corrupted, "patients.hla_profile_json")


def test_key_rotation_reads_old_key_and_writes_with_new_active_key(monkeypatch):
    old_key = bytes(range(32))
    new_key = bytes(range(32, 64))
    cfg = _settings({"key-old": old_key}, "key-old")
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)

    old_ciphertext = encrypt_text("rotating patient data", "simulations.explanation_json")
    assert old_ciphertext.startswith("cfenc:v1:key-old:")

    cfg = _settings({"key-old": old_key, "key-new": new_key}, "key-new")
    assert decrypt_text(old_ciphertext, "simulations.explanation_json") == "rotating patient data"

    new_ciphertext = encrypt_text("rotating patient data", "simulations.explanation_json")
    assert new_ciphertext.startswith("cfenc:v1:key-new:")
    assert decrypt_text(new_ciphertext, "simulations.explanation_json") == "rotating patient data"


def test_encrypted_sqlalchemy_types_store_ciphertext_and_return_typed_values(monkeypatch):
    from barekat_cell_therapy.models import encrypted_types

    cfg = _settings({"test-key": bytes(range(32))}, "test-key")
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)
    monkeypatch.setattr(encrypted_types, "get_settings", lambda: cfg)

    engine = create_engine("sqlite://")
    metadata = MetaData()
    records = Table(
        "encrypted_records",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("profile", EncryptedText("records.profile")),
        Column("response_probability", EncryptedFloat("records.response_probability")),
        Column("crs_grade", EncryptedInteger("records.crs_grade")),
        Column("predicted_response", EncryptedBoolean("records.predicted_response")),
    )
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            records.insert().values(
                id=1,
                profile='{"hla":"HLA-A*02:01"}',
                response_probability=0.73,
                crs_grade=2,
                predicted_response=True,
            )
        )
        raw = connection.execute(
            text(
                "SELECT profile, response_probability, crs_grade, predicted_response "
                "FROM encrypted_records WHERE id=1"
            )
        ).one()
        assert all(value.startswith("cfenc:v1:") for value in raw)

        restored = connection.execute(select(records).where(records.c.id == 1)).one()
        assert restored.profile == '{"hla":"HLA-A*02:01"}'
        assert restored.response_probability == pytest.approx(0.73)
        assert restored.crs_grade == 2
        assert restored.predicted_response is True


def test_local_json_storage_encrypts_on_disk_and_decrypts_on_read(tmp_path, monkeypatch):
    from barekat_cell_therapy.core import storage

    cfg = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_encryption_active_key_id="storage-key",
        phi_encryption_keys_json=json.dumps(
            {"storage-key": base64.b64encode(secrets.token_bytes(32)).decode("ascii")}
        ),
        storage_backend="local",
        app_env="development",
        local_storage_dir=str(tmp_path),
        s3_bucket="cellforge-test",
        s3_endpoint="http://unused",
        s3_access_key="unused",
        s3_secret_key="unused",
        s3_region="us-east-1",
    )
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)
    monkeypatch.setattr(storage, "get_settings", lambda: cfg)

    service = storage.StorageService()
    payload = {"patient_id": "PSEUDO_1", "hla": [{"allele": "HLA-A*02:01"}]}
    object_key = service.profile_key("PSEUDO_1")
    service.upload_json(payload, object_key)

    stored = (Path(tmp_path) / object_key).read_text(encoding="utf-8")
    assert stored.startswith("cfenc:v1:storage-key:")
    assert "HLA-A*02:01" not in stored
    assert service.download_json(object_key) == payload


def test_staging_rejects_disabled_or_invalid_phi_keyring():
    from barekat_cell_therapy.core.config import Settings

    def valid_settings(**overrides):
        db_password = secrets.token_urlsafe(32)
        redis_password = secrets.token_urlsafe(32)
        values = {
            "app_env": "staging",
            "secret_key": secrets.token_urlsafe(48),
            "auth_required": True,
            "debug": False,
            "bootstrap_admin_token": secrets.token_urlsafe(48),
            "audit_log_enabled": True,
            "phi_encryption_enabled": True,
            "phi_encryption_active_key_id": "test-1",
            "phi_encryption_keys_json": json.dumps(
                {"test-1": base64.b64encode(secrets.token_bytes(32)).decode("ascii")}
            ),
            "access_token_expire_minutes": 60,
            "storage_backend": "s3",
            "s3_access_key": "test-minio-user",
            "s3_secret_key": secrets.token_urlsafe(48),
            "database_url": f"postgresql+psycopg2://cellforge:{db_password}@postgres:5432/cellforge",
            "redis_url": f"redis://:{redis_password}@redis:6379/0",
            "celery_broker_url": f"redis://:{redis_password}@redis:6379/1",
            "celery_result_backend": f"redis://:{redis_password}@redis:6379/2",
        }
        values.update(overrides)
        return Settings(**values)

    with pytest.raises(ValueError, match="PHI_ENCRYPTION_ENABLED"):
        valid_settings(phi_encryption_enabled=False)
    with pytest.raises(ValueError, match="PHI_ENCRYPTION_KEYS_JSON"):
        valid_settings(phi_encryption_keys_json="not-json")
    with pytest.raises(ValueError, match="PHI encryption key"):
        valid_settings(phi_encryption_keys_json='{"test-1":"c2hvcnQ="}')


def test_production_rejects_loopback_redis_even_with_strong_password():
    from barekat_cell_therapy.core.config import Settings

    base = {
        "app_env": "staging",
        "secret_key": secrets.token_urlsafe(48),
        "auth_required": True,
        "debug": False,
        "bootstrap_admin_token": "CellForgeBootstrap2026_8nQ4zY7pK3",
        "audit_log_enabled": True,
        "phi_encryption_enabled": True,
        "phi_encryption_active_key_id": "test-1",
        "phi_encryption_keys_json": json.dumps({
            "test-1": base64.b64encode(bytes(range(32))).decode("ascii")
        }),
        "access_token_expire_minutes": 60,
        "storage_backend": "s3",
        "s3_access_key": "cellforge-minio",
        "s3_secret_key": "CellForgeMinioSecret2026_6rW2xP9kN4",
        "database_url": "postgresql+psycopg2://cellforge:DbSecretCellForge2026_8Kq3mT5vX9@postgres:5432/cellforge",
        "redis_url": "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/0",
        "celery_broker_url": "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/1",
        "celery_result_backend": "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/2",
    }
    for field, url in (
        ("redis_url", "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@localhost:6379/0"),
        ("celery_broker_url", "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@127.0.0.1:6379/1"),
        ("celery_result_backend", "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@[::1]:6379/2"),
    ):
        with pytest.raises(ValueError):
            Settings(**{**base, field: url})
    with pytest.raises(ValueError, match="TRUSTED_PROXY_IPS"):
        Settings(**{**base, "trusted_proxy_ips": "not-a-valid-cidr"})


def test_phi_object_migration_is_scoped_and_idempotent(tmp_path, monkeypatch):
    from barekat_cell_therapy.core import encryption

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from migrate_phi_storage_objects import migrate_local

    cfg = _settings({"migration-key": bytes(range(32))}, "migration-key")
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)

    profiles = tmp_path / "profiles"
    profiles.mkdir()
    patient_file = profiles / "PATIENT_TOKEN_1.json"
    patient_file.write_text('{"patient_id":"PATIENT_TOKEN_1","hla":[]}', encoding="utf-8")

    unrelated = tmp_path / "exports"
    unrelated.mkdir()
    other_file = unrelated / "readme.json"
    other_file.write_text('{"not":"a CellForge storage object"}', encoding="utf-8")

    assert migrate_local(tmp_path, "cellforge-test", apply=False) == (1, 0, 1)
    assert not patient_file.read_text(encoding="utf-8").startswith("cfenc:v1:")

    assert migrate_local(tmp_path, "cellforge-test", apply=True) == (1, 0, 1)
    encrypted = patient_file.read_text(encoding="utf-8")
    assert encrypted.startswith("cfenc:v1:migration-key:")
    assert "PATIENT_TOKEN_1" not in encrypted
    assert other_file.read_text(encoding="utf-8") == '{"not":"a CellForge storage object"}'

    assert migrate_local(tmp_path, "cellforge-test", apply=False) == (0, 1, 1)


def test_phi_database_migration_encrypts_existing_plaintext_rows(tmp_path, monkeypatch):
    """Exercise the real Alembic revisions against pre-existing plaintext records."""
    import importlib.util

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, text

    from barekat_cell_therapy.core import config as config_module
    from barekat_cell_therapy.core import encryption as encryption_module

    versions_dir = Path(__file__).resolve().parents[1] / "alembic" / "versions"

    def load_revision(filename: str, module_name: str):
        spec = importlib.util.spec_from_file_location(module_name, versions_dir / filename)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    initial = load_revision("001_initial_schema.py", "cellforge_migration_001")
    auth_audit = load_revision("002_phase2_auth_audit.py", "cellforge_migration_002")
    phi = load_revision("003_phi_encryption.py", "cellforge_migration_003")

    monkeypatch.setattr(config_module, "get_settings", lambda: SimpleNamespace(
        **{
            "phi_encryption_enabled": True,
            "phi_encryption_active_key_id": "migration-key",
            "phi_encryption_keys_json": json.dumps({
                "migration-key": base64.b64encode(bytes(range(32))).decode("ascii")
            }),
            "app_env": "staging",
        }
    ))
    monkeypatch.setattr(encryption_module, "get_settings", config_module.get_settings)

    engine = create_engine(f"sqlite:///{tmp_path / 'legacy-phi.db'}")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            initial.upgrade()
            auth_audit.upgrade()

        # Seed the exact plaintext shape produced by the pre-encryption schema.
        connection.execute(
            text(
                "INSERT INTO patients "
                "(patient_id, status, hla_profile_json, antigen_expression_json, "
                "best_target_antigen, profile_object_key) "
                "VALUES (:id, 'profiled', :hla, :antigens, 'CD19', :object_key)"
            ),
            {
                "id": "LEGACY_MIGRATION_PATIENT",
                "hla": '[{"allele":"HLA-A*02:01","copies":1}]',
                "antigens": '[{"antigen":"CD19","expression_pct":80.0}]',
                "object_key": "profiles/LEGACY_MIGRATION_PATIENT.json",
            },
        )
        connection.execute(
            text(
                "INSERT INTO car_designs "
                "(design_id, patient_id, target_antigen, car_version, scfv_affinity, "
                "costimulatory_domains, design_json, design_object_key) "
                "VALUES ('LEGACY_MIGRATION_DESIGN', 'LEGACY_MIGRATION_PATIENT', "
                "'CD19', 'CARv2', 0.77, 'CD28+4-1BB', '{\"target_antigen\":\"CD19\"}', "
                "'car-designs/LEGACY_MIGRATION_DESIGN.json')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO simulations "
                "(simulation_id, patient_id, design_id, status, response_probability, "
                "predicted_response, crs_grade, neurotoxicity_risk, efficacy_score, "
                "safety_score, longitudinal_json, explanation_json) "
                "VALUES ('LEGACY_MIGRATION_SIM', 'LEGACY_MIGRATION_PATIENT', "
                "'LEGACY_MIGRATION_DESIGN', 'completed', 0.71, 1, 1, 0.12, 0.7, 0.8, "
                ":longitudinal, :explanation)"
            ),
            {
                "longitudinal": '[{"day":1,"response":true}]',
                "explanation": '{"method":"legacy"}',
            },
        )
        # Omit vector_type to exercise the old PostgreSQL/SQLite server-side default.
        connection.execute(
            text(
                "INSERT INTO production_protocols "
                "(protocol_id, patient_id, design_id, transduction_efficiency, "
                "target_cell_dose, protocol_json) "
                "VALUES ('LEGACY_MIGRATION_PROTOCOL', 'LEGACY_MIGRATION_PATIENT', "
                "'LEGACY_MIGRATION_DESIGN', 0.5, 100000000.0, '{\"step\":\"transduction\"}')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO batch_jobs (job_id, job_type, status, total_items, "
                "completed_items, results_json) "
                "VALUES ('LEGACY-MIGRATION-JOB-00000000001', 'simulate', 'completed', "
                "1, 1, '[{\"simulation_id\":\"LEGACY_MIGRATION_SIM\"}]')"
            )
        )

        with Operations.context(context):
            phi.upgrade()

        table_columns = {
            "patients": [
                ("hla_profile_json", "patients.hla_profile_json"),
                ("antigen_expression_json", "patients.antigen_expression_json"),
                ("best_target_antigen", "patients.best_target_antigen"),
            ],
            "car_designs": [
                ("target_antigen", "car_designs.target_antigen"),
                ("scfv_affinity", "car_designs.scfv_affinity"),
                ("costimulatory_domains", "car_designs.costimulatory_domains"),
                ("design_json", "car_designs.design_json"),
            ],
            "simulations": [
                ("response_probability", "simulations.response_probability"),
                ("predicted_response", "simulations.predicted_response"),
                ("crs_grade", "simulations.crs_grade"),
                ("neurotoxicity_risk", "simulations.neurotoxicity_risk"),
                ("efficacy_score", "simulations.efficacy_score"),
                ("safety_score", "simulations.safety_score"),
                ("longitudinal_json", "simulations.longitudinal_json"),
                ("explanation_json", "simulations.explanation_json"),
            ],
            "production_protocols": [
                ("vector_type", "production_protocols.vector_type"),
                ("transduction_efficiency", "production_protocols.transduction_efficiency"),
                ("target_cell_dose", "production_protocols.target_cell_dose"),
                ("protocol_json", "production_protocols.protocol_json"),
            ],
            "batch_jobs": [("results_json", "batch_jobs.results_json")],
        }

        for table, columns in table_columns.items():
            row = connection.execute(
                text(f"SELECT {', '.join(column for column, _ in columns)} "
                     f"FROM {table} WHERE id=1")
            ).one()
            for value, (column, context_name) in zip(row, columns, strict=True):
                assert isinstance(value, str) and value.startswith("cfenc:v1:migration-key:"), (
                    table, column, value
                )
                assert decrypt_text(value, context_name)

        migrated_vector = connection.execute(
            text(
                "SELECT vector_type FROM production_protocols "
                "WHERE protocol_id='LEGACY_MIGRATION_PROTOCOL'"
            )
        ).scalar_one()
        assert decrypt_text(migrated_vector, "production_protocols.vector_type") == "lentiviral"

        pragma = connection.execute(text("PRAGMA table_info(production_protocols)")).all()
        vector_column = next(column for column in pragma if column[1] == "vector_type")
        assert vector_column[4] is None, "plaintext server default must be removed after encryption"

    engine.dispose()


def test_storage_service_rejects_path_traversal_and_unapproved_namespaces(tmp_path, monkeypatch):
    from barekat_cell_therapy.core import storage

    cfg = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_encryption_active_key_id="storage-key",
        phi_encryption_keys_json=json.dumps({
            "storage-key": base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        }),
        storage_backend="local",
        app_env="development",
        local_storage_dir=str(tmp_path),
        s3_bucket="cellforge-test",
        s3_endpoint="http://unused",
        s3_access_key="unused",
        s3_secret_key="unused",
        s3_region="us-east-1",
    )
    monkeypatch.setattr(storage, "get_settings", lambda: cfg)
    service = storage.StorageService()

    for valid_key in (
        "profiles/PATIENT_1.json",
        "car-designs/CAR_1.json",
        "simulations/SIM_1.json",
        "protocols/PATIENT_1/CAR_1.json",
    ):
        assert storage._validate_object_key(valid_key) == valid_key

    for invalid_key in (
        "../escape.json",
        "/profiles/PATIENT_1.json",
        "profiles/../../escape.json",
        "profiles/..%2fescape.json",
        "profiles\\\\PATIENT_1.json",
        "exports/PATIENT_1.json",
        "protocols/PATIENT_1/../../escape.json",
        "profiles/PATIENT_1.txt",
    ):
        with pytest.raises(ValueError):
            service.upload_bytes(b"must-not-be-written", invalid_key)
        with pytest.raises(ValueError):
            service.download_bytes(invalid_key)

    assert not (tmp_path.parent / "escape.json").exists()


def test_local_storage_rejects_symlink_escape_and_symlink_leaf(tmp_path, monkeypatch):
    from barekat_cell_therapy.core import storage

    cfg = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_encryption_active_key_id="storage-key",
        phi_encryption_keys_json=json.dumps({
            "storage-key": base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        }),
        storage_backend="local",
        app_env="development",
        local_storage_dir=str(tmp_path / "storage"),
        s3_bucket="cellforge-test",
        s3_endpoint="http://unused",
        s3_access_key="unused",
        s3_secret_key="unused",
        s3_region="us-east-1",
    )
    monkeypatch.setattr(storage, "get_settings", lambda: cfg)
    service = storage.StorageService()

    outside = tmp_path / "outside"
    outside.mkdir()
    storage_root = Path(cfg.local_storage_dir)
    storage_root.mkdir()

    (storage_root / "profiles").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes"):
        service.upload_bytes(b"outside", "profiles/ESCAPE.json")
    with pytest.raises(ValueError, match="escapes"):
        service.download_bytes("profiles/ESCAPE.json")
    assert not (outside / "ESCAPE.json").exists()

    (storage_root / "profiles").unlink()
    (storage_root / "profiles").mkdir()
    secret_file = outside / "secret.json"
    secret_file.write_text("external", encoding="utf-8")
    (storage_root / "profiles" / "LEAF.json").symlink_to(secret_file)

    with pytest.raises(ValueError, match="symlink"):
        service.upload_bytes(b"overwrite", "profiles/LEAF.json")
    with pytest.raises(ValueError, match="symlink"):
        service.download_bytes("profiles/LEAF.json")
    assert secret_file.read_text(encoding="utf-8") == "external"


def _fake_kms_client(key_arn: str):
    class FakeKMS:
        def __init__(self):
            self.keys = {}
            self.generate_calls = 0
            self.decrypt_calls = 0
            self.last_context = None

        def describe_key(self, KeyId):
            assert KeyId == key_arn
            return {
                "KeyMetadata": {
                    "Arn": key_arn,
                    "KeyManager": "CUSTOMER",
                    "KeySpec": "SYMMETRIC_DEFAULT",
                    "KeyUsage": "ENCRYPT_DECRYPT",
                    "KeyState": "Enabled",
                }
            }

        def get_key_rotation_status(self, KeyId):
            assert KeyId == key_arn
            return {"KeyRotationEnabled": True}

        def generate_data_key(self, KeyId, KeySpec, EncryptionContext):
            assert KeyId == key_arn
            assert KeySpec == "AES_256"
            assert EncryptionContext["application"] == "CellForge"
            assert "context_sha256" in EncryptionContext
            assert len(EncryptionContext) == 3
            self.generate_calls += 1
            counter = self.generate_calls
            # Return a fresh deterministic 256-bit DEK per request so tests
            # verify envelope-level key uniqueness without depending on AWS.
            plaintext_key = bytes((index + counter) % 256 for index in range(32))
            wrapped_key = f"wrapped-test-dek-{counter}".encode("ascii")
            self.keys[wrapped_key] = (plaintext_key, dict(EncryptionContext))
            self.last_context = dict(EncryptionContext)
            return {
                "Plaintext": plaintext_key,
                "CiphertextBlob": wrapped_key,
                "KeyId": key_arn,
            }

        def decrypt(self, KeyId, CiphertextBlob, EncryptionContext):
            assert KeyId == key_arn
            if CiphertextBlob not in self.keys:
                raise ValueError("Unknown wrapped data key")
            plaintext_key, expected_context = self.keys[CiphertextBlob]
            if EncryptionContext != expected_context:
                raise ValueError("KMS encryption context mismatch")
            self.decrypt_calls += 1
            return {"Plaintext": plaintext_key}

    return FakeKMS()


def _kms_settings(key_arn: str, **overrides):
    values = {
        "phi_encryption_enabled": True,
        "phi_encryption_provider": "aws_kms",
        "phi_encryption_active_key_id": "",
        "phi_encryption_keys_json": "",
        "phi_encryption_legacy_keys_json": "",
        "phi_encryption_migration_complete": True,
        "phi_kms_key_id": key_arn,
        "phi_kms_region": "eu-central-1",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_kms_envelope_encrypts_with_unique_per_value_deks_and_context_binding(monkeypatch):
    key_arn = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"
    cfg = _kms_settings(key_arn)
    fake_kms = _fake_kms_client(key_arn)
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)
    monkeypatch.setattr(encryption.boto3, "client", lambda service, **kwargs: fake_kms)

    context = "patients.hla_profile_json"
    envelope_a = encrypt_text("sensitive patient payload", context)
    envelope_b = encrypt_text("sensitive patient payload", context)
    assert envelope_a.startswith("cfenc:kms:v1:")
    assert "sensitive patient payload" not in envelope_a
    assert context not in envelope_a
    # The wrapped DEK field is unique for each GenerateDataKey call.
    assert envelope_a.split(":")[5] != envelope_b.split(":")[5]
    assert decrypt_text(envelope_a, context) == "sensitive patient payload"
    assert decrypt_text(envelope_b, context) == "sensitive patient payload"
    assert fake_kms.generate_calls == 2
    assert fake_kms.decrypt_calls == 2
    assert context not in str(fake_kms.last_context)

    with pytest.raises(EncryptedValueError):
        decrypt_text(envelope_a, "patients.antigen_expression_json")


def test_kms_generation_failure_fails_closed_without_static_fallback(monkeypatch):
    key_arn = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"
    cfg = _kms_settings(
        key_arn,
        phi_encryption_keys_json=json.dumps({
            "fallback-key": base64.b64encode(bytes(range(32))).decode("ascii")
        }),
        phi_encryption_active_key_id="fallback-key",
    )
    fake_kms = _fake_kms_client(key_arn)

    def deny_generate_data_key(**kwargs):
        raise PermissionError("KMS GenerateDataKey denied")

    fake_kms.generate_data_key = deny_generate_data_key
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)
    monkeypatch.setattr(encryption.boto3, "client", lambda service, **kwargs: fake_kms)

    with pytest.raises(EncryptionConfigurationError, match="AWS KMS data-key generation failed"):
        encrypt_text("must-not-fall-back-to-static", "patients.hla_profile_json")
    assert fake_kms.decrypt_calls == 0


def test_kms_startup_validation_checks_customer_key_rotation_and_permissions(monkeypatch):
    key_arn = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"
    cfg = _kms_settings(key_arn)
    fake_kms = _fake_kms_client(key_arn)
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)
    monkeypatch.setattr(encryption.boto3, "client", lambda service, **kwargs: fake_kms)

    status = encryption.validate_kms_configuration()
    assert status["key_arn"] == key_arn
    assert status["key_state"] == "Enabled"
    assert status["automatic_rotation"] == "enabled"
    assert status["runtime_permissions"] == "GenerateDataKey+Decrypt verified"
    assert fake_kms.generate_calls == 1
    assert fake_kms.decrypt_calls == 1


def test_kms_startup_validation_requires_consistent_legacy_migration_state(monkeypatch):
    key_arn = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"

    incomplete_without_legacy_key = _kms_settings(
        key_arn,
        phi_encryption_migration_complete=False,
    )
    monkeypatch.setattr(encryption, "get_settings", lambda: incomplete_without_legacy_key)
    with pytest.raises(encryption.EncryptionConfigurationError, match="Legacy PHI keyring"):
        encryption.validate_kms_configuration()

    completed_with_legacy_key = _kms_settings(
        key_arn,
        phi_encryption_legacy_keys_json=json.dumps({
            "legacy-key": base64.b64encode(bytes(range(32))).decode("ascii")
        }),
        phi_encryption_migration_complete=True,
    )
    monkeypatch.setattr(encryption, "get_settings", lambda: completed_with_legacy_key)
    with pytest.raises(encryption.EncryptionConfigurationError, match="Legacy PHI keyring"):
        encryption.validate_kms_configuration()


def test_kms_startup_validation_fails_closed_when_rotation_is_disabled(monkeypatch):
    key_arn = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"
    cfg = _kms_settings(key_arn)
    fake_kms = _fake_kms_client(key_arn)
    fake_kms.get_key_rotation_status = lambda KeyId: {"KeyRotationEnabled": False}
    monkeypatch.setattr(encryption, "get_settings", lambda: cfg)
    monkeypatch.setattr(encryption.boto3, "client", lambda service, **kwargs: fake_kms)

    with pytest.raises(encryption.EncryptionConfigurationError, match="Automatic rotation"):
        encryption.validate_kms_configuration()


def test_kms_mode_can_read_legacy_static_envelopes_but_writes_kms(monkeypatch):
    key_arn = "arn:aws:kms:eu-central-1:123456789012:key/12345678-1234-1234-1234-1234567890ab"
    legacy_key = bytes(range(32))
    legacy_cfg = _settings({"legacy-key": legacy_key}, "legacy-key")
    monkeypatch.setattr(encryption, "get_settings", lambda: legacy_cfg)
    legacy_envelope = encrypt_text("legacy encrypted value", "patients.hla_profile_json")

    kms_cfg = _kms_settings(
        key_arn,
        phi_encryption_legacy_keys_json=json.dumps({
            "legacy-key": base64.b64encode(legacy_key).decode("ascii")
        }),
        phi_encryption_migration_complete=False,
    )
    fake_kms = _fake_kms_client(key_arn)
    monkeypatch.setattr(encryption, "get_settings", lambda: kms_cfg)
    monkeypatch.setattr(encryption.boto3, "client", lambda service, **kwargs: fake_kms)

    assert decrypt_text(legacy_envelope, "patients.hla_profile_json") == "legacy encrypted value"
    kms_envelope = encrypt_text("new KMS encrypted value", "patients.hla_profile_json")
    assert kms_envelope.startswith("cfenc:kms:v1:")
    assert decrypt_text(kms_envelope, "patients.hla_profile_json") == "new KMS encrypted value"


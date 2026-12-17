"""PHI encryption, authenticated context binding, storage and key rotation tests."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, select, text

from barekat_cell_therapy.core import encryption
from barekat_cell_therapy.core.encryption import EncryptedValueError, decrypt_text, encrypt_text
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
        phi_encryption_keys_json=(
            '{"storage-key":"MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="}'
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
        values = {
            "app_env": "staging",
            "secret_key": "CellForgeAppKey2026_7qM9xT4pR2vA",
            "auth_required": True,
            "debug": False,
            "bootstrap_admin_token": "CellForgeBootstrap2026_8nQ4zY7pK3",
            "audit_log_enabled": True,
            "phi_encryption_enabled": True,
            "phi_encryption_active_key_id": "test-1",
            "phi_encryption_keys_json": json.dumps(
                {"test-1": base64.b64encode(bytes(range(32))).decode("ascii")}
            ),
            "access_token_expire_minutes": 60,
            "storage_backend": "s3",
            "s3_access_key": "cellforge-minio",
            "s3_secret_key": "CellForgeMinioSecret2026_6rW2xP9kN4",
            "database_url": "postgresql+psycopg2://cellforge:DbSecretCellForge2026_8Kq3mT5vX9@postgres:5432/cellforge",
            "redis_url": "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/0",
            "celery_broker_url": "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/1",
            "celery_result_backend": "redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/2",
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
        "secret_key": "CellForgeAppKey2026_7qM9xT4pR2vA",
        "auth_required": True,
        "debug": False,
        "bootstrap_admin_token": "CellForgeBootstrap2026_8nQ4zY7pK3",
        "audit_log_enabled": True,
        "phi_encryption_enabled": True,
        "phi_encryption_key_provider": "aws_kms",
        "phi_encryption_kms_key_id": "alias/cellforge-test",
        "aws_region": "eu-central-1",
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
        phi_encryption_keys_json=(
            '{"storage-key":"MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="}'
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
        phi_encryption_keys_json=(
            '{"storage-key":"MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="}'
        ),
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


def test_aws_kms_unwrap_uses_application_and_key_id_encryption_context(monkeypatch):
    wrapped_key = base64.b64encode(b"opaque-wrapped-data-key").decode("ascii")
    plaintext_key = bytes(range(32))
    key_id = "phi-2026-01"
    config = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_encryption_active_key_id=key_id,
        phi_encryption_keys_json=json.dumps({key_id: wrapped_key}),
        phi_encryption_key_provider="aws_kms",
        phi_encryption_kms_key_id="arn:aws:kms:eu-central-1:123456789012:key/test",
        aws_region="eu-central-1",
    )
    calls = []

    class FakeKMS:
        def decrypt(self, **kwargs):
            calls.append(kwargs)
            return {"Plaintext": plaintext_key}

    monkeypatch.setattr(encryption, "get_settings", lambda: config)
    monkeypatch.setattr(
        encryption.boto3,
        "client",
        lambda service, region_name: FakeKMS(),
    )
    encryption._kms_unwrap_data_key.cache_clear()
    try:
        assert encryption.validate_keyring() == {key_id: plaintext_key}
    finally:
        encryption._kms_unwrap_data_key.cache_clear()

    assert calls == [{
        "CiphertextBlob": base64.b64decode(wrapped_key),
        "KeyId": config.phi_encryption_kms_key_id,
        "EncryptionContext": {
            "application": "barekat-cell-therapy",
            "purpose": "phi-encryption",
            "key_id": key_id,
        },
    }]


def test_legacy_kms_wrapped_key_falls_back_only_on_invalid_context(monkeypatch):
    from botocore.exceptions import ClientError

    wrapped_key = base64.b64encode(b"legacy-context-free-ciphertext").decode("ascii")
    plaintext_key = bytes(range(32))
    key_id = "phi-legacy-01"
    config = SimpleNamespace(
        phi_encryption_enabled=True,
        phi_encryption_active_key_id=key_id,
        phi_encryption_keys_json=json.dumps({key_id: wrapped_key}),
        phi_encryption_key_provider="aws_kms",
        phi_encryption_kms_key_id="arn:aws:kms:eu-central-1:123456789012:key/test",
        aws_region="eu-central-1",
    )
    calls = []

    class FakeKMS:
        def decrypt(self, **kwargs):
            calls.append(kwargs)
            if "EncryptionContext" in kwargs:
                raise ClientError(
                    {"Error": {"Code": "InvalidCiphertextException", "Message": "legacy key"}},
                    "Decrypt",
                )
            return {"Plaintext": plaintext_key}

    monkeypatch.setattr(encryption, "get_settings", lambda: config)
    monkeypatch.setattr(encryption.boto3, "client", lambda service, region_name: FakeKMS())
    encryption._kms_unwrap_data_key.cache_clear()
    try:
        assert encryption.validate_keyring() == {key_id: plaintext_key}
    finally:
        encryption._kms_unwrap_data_key.cache_clear()

    assert len(calls) == 2
    assert "EncryptionContext" in calls[0]
    assert "EncryptionContext" not in calls[1]

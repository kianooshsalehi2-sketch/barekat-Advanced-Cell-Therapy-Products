"""Tests for security helpers."""

import hashlib

import pytest

from barekat_cell_therapy.core.security import (
    create_access_token,
    hash_password,
    verify_access_token,
    verify_password,
    password_hash_needs_upgrade,
    PASSWORD_HASH_ITERATIONS,
)


def test_password_roundtrip():
    hashed = hash_password("secret123")
    assert verify_password("secret123", hashed)
    assert not verify_password("wrong", hashed)


def test_password_hash_uses_current_work_factor_and_is_versioned():
    hashed = hash_password("strong-test-password")
    parts = hashed.split("$")
    assert parts[0] == "pbkdf2_sha256"
    assert int(parts[1]) == PASSWORD_HASH_ITERATIONS == 600_000
    assert verify_password("strong-test-password", hashed)
    assert not password_hash_needs_upgrade(hashed)


def test_legacy_password_hash_verifies_and_requires_upgrade():
    salt = "legacy-salt"
    digest = hashlib.pbkdf2_hmac(
        "sha256", b"legacy-password", salt.encode(), 120_000
    ).hex()
    legacy_hash = f"{salt}${digest}"
    assert verify_password("legacy-password", legacy_hash)
    assert not verify_password("wrong-password", legacy_hash)
    assert password_hash_needs_upgrade(legacy_hash)


def test_jwt_roundtrip():
    token = create_access_token("USR_1", "clinician", "a@b.com")
    payload = verify_access_token(token)
    assert payload["sub"] == "USR_1"
    assert payload["role"] == "clinician"


def test_staging_object_storage_fails_closed(monkeypatch, tmp_path):
    from barekat_cell_therapy.core import storage as storage_module
    from barekat_cell_therapy.core.config import Settings

    settings = Settings(
        app_env="staging",
        secret_key="CellForgeAppKey2026_7qM9xT4pR2vA",
        auth_required=True,
        bootstrap_admin_token="CellForgeBootstrap2026_8nQ4zY7pK3",
        storage_backend="s3",
        s3_access_key="test-minio-user",
        s3_secret_key="CellForgeMinioSecret2026_6rW2xP9kN4",
        database_url="postgresql+psycopg2://cellforge:DbSecretCellForge2026_8Kq3mT5vX9@postgres:5432/cellforge",
        redis_url="redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/0",
        celery_broker_url="redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/1",
        celery_result_backend="redis://:RedisSecretCellForge2026_9Lp4xR7wZ@redis:6379/2",
        phi_encryption_enabled=True,
        phi_encryption_active_key_id="test-1",
        phi_encryption_keys_json='{"test-1":"MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="}',
        local_storage_dir=str(tmp_path),
    )
    monkeypatch.setattr(storage_module, "get_settings", lambda: settings)

    class FailingS3Client:
        def head_bucket(self, **kwargs):
            raise RuntimeError("S3 unavailable")

        def create_bucket(self, **kwargs):
            raise RuntimeError("S3 unavailable")

        def upload_fileobj(self, *args, **kwargs):
            raise RuntimeError("S3 unavailable")

        def download_fileobj(self, *args, **kwargs):
            raise RuntimeError("S3 unavailable")

    service = storage_module.StorageService()
    service.client = FailingS3Client()
    with pytest.raises(RuntimeError, match="S3 unavailable"):
        service.upload_bytes(b"patient-data", "profiles/TEST.json")
    with pytest.raises(RuntimeError, match="S3 unavailable"):
        service.download_bytes("profiles/TEST.json")
    assert not (tmp_path / "profiles" / "TEST.json").exists()

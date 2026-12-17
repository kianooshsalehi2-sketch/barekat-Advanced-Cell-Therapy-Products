"""Tests for security helpers."""

import pytest

from barekat_cell_therapy.core.security import (
    create_access_token,
    hash_password,
    verify_access_token,
    verify_password,
)


def test_password_roundtrip():
    hashed = hash_password("secret123")
    assert verify_password("secret123", hashed)
    assert not verify_password("wrong", hashed)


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
        secret_key="s" * 40,
        auth_required=True,
        bootstrap_admin_token="b" * 40,
        storage_backend="s3",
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

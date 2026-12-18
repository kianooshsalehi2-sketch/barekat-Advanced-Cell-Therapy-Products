"""Security regression tests for strict object-storage deployment behavior."""

from types import SimpleNamespace

import pytest

from barekat_cell_therapy.core import storage as storage_module


class FakeObjectStorageClient:
    def __init__(self, head_error=None):
        self.head_error = head_error
        self.created = 0

    def head_bucket(self, **kwargs):
        if self.head_error:
            raise self.head_error
        return {}

    def create_bucket(self, **kwargs):
        self.created += 1
        return {}


def _settings(app_env):
    return SimpleNamespace(
        app_env=app_env,
        storage_backend="s3",
        local_storage_dir="data/uploads",
        s3_bucket="cellforge-test",
        s3_endpoint="http://minio:9000",
        s3_access_key="cellforge-test",
        s3_secret_key="not-used-by-this-unit-test",
        s3_region="us-east-1",
    )


@pytest.mark.parametrize("app_env", ["staging", "production"])
def test_strict_storage_never_attempts_runtime_bucket_creation(monkeypatch, app_env):
    client = FakeObjectStorageClient(head_error=PermissionError("bucket unavailable"))
    monkeypatch.setattr(storage_module, "get_settings", lambda: _settings(app_env))
    monkeypatch.setattr(storage_module.boto3, "client", lambda *args, **kwargs: client)

    storage = storage_module.StorageService()
    with pytest.raises(PermissionError):
        storage.ensure_bucket()

    assert client.created == 0


def test_development_storage_can_create_a_missing_bucket(monkeypatch):
    client = FakeObjectStorageClient(head_error=RuntimeError("not found"))
    monkeypatch.setattr(storage_module, "get_settings", lambda: _settings("development"))
    monkeypatch.setattr(storage_module.boto3, "client", lambda *args, **kwargs: client)

    storage = storage_module.StorageService()
    storage.ensure_bucket()

    assert client.created == 1

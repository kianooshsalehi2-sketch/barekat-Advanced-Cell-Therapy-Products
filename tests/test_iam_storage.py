"""Workload-identity regression tests for production S3 storage clients."""
from types import SimpleNamespace

from barekat_cell_therapy.core import storage


def test_s3_client_uses_default_workload_identity_chain_without_static_keys(monkeypatch, tmp_path):
    captured = {}

    def client_spy(service, **kwargs):
        captured["service"] = service
        captured["kwargs"] = kwargs
        return object()

    settings = SimpleNamespace(
        s3_bucket="cellforge-production",
        storage_backend="s3",
        app_env="production",
        local_storage_dir=str(tmp_path),
        s3_endpoint="https://s3.eu-central-1.amazonaws.com",
        s3_region="eu-central-1",
        s3_use_iam_role=True,
        s3_access_key="",
        s3_secret_key="",
    )
    monkeypatch.setattr(storage, "get_settings", lambda: settings)
    monkeypatch.setattr(storage.boto3, "client", client_spy)

    service = storage.StorageService()

    assert service.client is not None
    assert captured["service"] == "s3"
    assert captured["kwargs"]["region_name"] == "eu-central-1"
    assert "aws_access_key_id" not in captured["kwargs"]
    assert "aws_secret_access_key" not in captured["kwargs"]


def test_non_iam_staging_keeps_explicit_minio_credentials(monkeypatch, tmp_path):
    captured = {}

    def client_spy(service, **kwargs):
        captured.update(kwargs)
        return object()

    settings = SimpleNamespace(
        s3_bucket="cellforge-staging",
        storage_backend="s3",
        app_env="staging",
        local_storage_dir=str(tmp_path),
        s3_endpoint="http://minio:9000",
        s3_region="us-east-1",
        s3_use_iam_role=False,
        s3_access_key="staging-minio-user",
        s3_secret_key="staging-minio-secret",
    )
    monkeypatch.setattr(storage, "get_settings", lambda: settings)
    monkeypatch.setattr(storage.boto3, "client", client_spy)

    storage.StorageService()

    assert captured["aws_access_key_id"] == "staging-minio-user"
    assert captured["aws_secret_access_key"] == "staging-minio-secret"

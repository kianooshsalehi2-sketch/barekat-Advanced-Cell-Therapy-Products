"""Tests for S3 credential-chain selection."""

from types import SimpleNamespace

import pytest

from barekat_cell_therapy.core import storage


def _settings(**overrides):
    values = {
        "s3_bucket": "cellforge-test",
        "storage_backend": "s3",
        "local_storage_dir": "unused",
        "s3_endpoint": "https://s3.example.invalid",
        "s3_access_key": "",
        "s3_secret_key": "",
        "s3_region": "us-east-1",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_s3_client_uses_default_credential_chain_when_static_keys_are_absent(monkeypatch):
    captured = {}

    def fake_client(service_name, **kwargs):
        captured["service_name"] = service_name
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(storage, "get_settings", lambda: _settings())
    monkeypatch.setattr(storage.boto3, "client", fake_client)

    service = storage.StorageService()

    assert service.client is not None
    assert captured["service_name"] == "s3"
    assert "aws_access_key_id" not in captured["kwargs"]
    assert "aws_secret_access_key" not in captured["kwargs"]


def test_s3_client_uses_both_explicit_credentials_when_configured(monkeypatch):
    captured = {}

    def fake_client(service_name, **kwargs):
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(
        storage,
        "get_settings",
        lambda: _settings(
            s3_access_key="test-access-key-012345",
            s3_secret_key="s" * 40,
        ),
    )
    monkeypatch.setattr(storage.boto3, "client", fake_client)

    storage.StorageService()

    assert captured["kwargs"]["aws_access_key_id"] == "test-access-key-012345"
    assert captured["kwargs"]["aws_secret_access_key"] == "s" * 40


def test_s3_client_rejects_partial_static_credentials(monkeypatch):
    monkeypatch.setattr(
        storage,
        "get_settings",
        lambda: _settings(s3_access_key="only-access-key"),
    )
    with pytest.raises(storage.StorageError, match="must be supplied together"):
        storage.StorageService()

"""Storage failure behavior must be explicit across environments."""

import pytest

from barekat_cell_therapy.core.config import Settings
from barekat_cell_therapy.core.storage import StorageService


class FailingS3:
    def __init__(self):
        self.create_bucket_calls = 0

    def head_bucket(self, **kwargs):
        raise RuntimeError("S3 unavailable")

    def create_bucket(self, **kwargs):
        self.create_bucket_calls += 1
        raise RuntimeError("S3 unavailable")

    def upload_fileobj(self, *args, **kwargs):
        raise RuntimeError("S3 unavailable")

    def download_fileobj(self, *args, **kwargs):
        raise RuntimeError("S3 unavailable")


def _settings(tmp_path, app_env):
    values = {
        "app_env": app_env,
        "local_storage_dir": str(tmp_path),
        "storage_backend": "s3",
    }
    if app_env in {"staging", "production"}:
        values.update(
            {
                "secret_key": "s" * 48,
                "auth_required": True,
                "debug": False,
                "audit_log_enabled": True,
                "s3_endpoint": "https://objects.example.invalid",
                "s3_access_key": "cellforge-prod",
                "s3_secret_key": "p" * 48,
                "phi_encryption_enabled": True,
                "phi_secrets_manager_secret_id": "arn:aws:secretsmanager:eu-central-1:123456789012:secret:cellforge-test",
                "s3_sse_kms_key_id": "arn:aws:kms:eu-central-1:123456789012:key/test-key",
                "redis_url": "rediss://redis.example.invalid:6380/0",
                "celery_broker_url": "rediss://redis.example.invalid:6380/1",
                "celery_result_backend": "rediss://redis.example.invalid:6380/2",
            }
        )
    return Settings(**values)


def _service(monkeypatch, tmp_path, app_env):
    if app_env in {"staging", "production"}:
        # These tests isolate storage fallback semantics, not the PHI deployment gate.
        monkeypatch.setattr(
            "barekat_cell_therapy.core.config.PHI_ENCRYPTION_IMPLEMENTED", True
        )
    settings = _settings(tmp_path, app_env)
    monkeypatch.setattr(
        "barekat_cell_therapy.core.storage.get_settings", lambda: settings
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.core.storage.boto3.client",
        lambda *args, **kwargs: FailingS3(),
    )
    return StorageService()


def test_production_never_provisions_bucket_at_runtime(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "production")

    with pytest.raises(RuntimeError, match="S3 unavailable"):
        service.ensure_bucket()

    assert service.client.create_bucket_calls == 0


def test_production_upload_fails_closed_without_local_fallback(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "production")
    with pytest.raises(RuntimeError, match="S3 unavailable"):
        service.upload_bytes(b"research-artifact", "test/object.bin")
    assert not (tmp_path / "test/object.bin").exists()


def test_production_download_fails_closed_without_local_fallback(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "production")
    (tmp_path / "test").mkdir()
    (tmp_path / "test/object.bin").write_bytes(b"stale-local-copy")
    with pytest.raises(RuntimeError, match="S3 unavailable"):
        service.download_bytes("test/object.bin")


def test_development_keeps_local_fallback(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "development")
    uri = service.upload_bytes(b"dev-artifact", "test/object.bin")
    assert uri.endswith("test/object.bin")
    assert not uri.startswith("s3://")
    assert service.download_bytes("test/object.bin") == b"dev-artifact"



def test_project_object_keys_hide_subject_identifiers_and_are_namespaced():
    # Key construction is independent of an initialized S3 client.
    service = object.__new__(StorageService)
    subject_id = "../../outside/path?name=patient-001"
    project_id = "PRJ_ABC123"

    profile_key = service.profile_key(subject_id, project_id)
    protocol_key = service.protocol_key(subject_id, "DESIGN_001", project_id)

    assert profile_key.startswith(f"projects/{project_id}/profiles/")
    assert protocol_key.startswith(f"projects/{project_id}/protocols/")
    assert subject_id not in profile_key
    assert subject_id not in protocol_key
    assert ".." not in profile_key.split("/")[-1]
    assert ".." not in protocol_key.split("/")[-2]


def test_storage_rejects_traversal_and_absolute_object_keys(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "development")
    outside = tmp_path.parent / "escape.bin"

    for key in ("../escape.bin", "nested/../../escape.bin", "/absolute.bin", r"..\\escape.bin", "nested//file.bin"):
        with pytest.raises(ValueError, match="Invalid object key"):
            service.upload_bytes(b"blocked", key)
        with pytest.raises(ValueError, match="Invalid object key"):
            service.download_bytes(key)

    assert not outside.exists()


def test_storage_rejects_symlink_escape_from_local_root(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "development")
    outside = tmp_path.parent / "outside-storage"
    outside.mkdir()
    (tmp_path / "linked").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="outside the local storage directory"):
        service.upload_bytes(b"blocked", "linked/escape.bin")
    with pytest.raises(ValueError, match="outside the local storage directory"):
        service.download_bytes("linked/escape.bin")
    assert not (outside / "escape.bin").exists()



def test_staging_upload_fails_closed_without_local_fallback(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "staging")
    with pytest.raises(RuntimeError, match="S3 unavailable"):
        service.upload_bytes(b"research-artifact", "test/object.bin")
    assert not (tmp_path / "test/object.bin").exists()


def test_patient_object_json_is_encrypted_at_rest_and_round_trips(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SECRET_KEY", "phi-storage-test-secret-key-at-least-32-bytes")
    monkeypatch.delenv("PHI_KEYRING_JSON", raising=False)
    from barekat_cell_therapy.core.config import get_settings
    from barekat_cell_therapy.core.phi import _load_keyring

    get_settings.cache_clear()
    _load_keyring.cache_clear()
    service = _service(monkeypatch, tmp_path, "development")
    key = "projects/PRJ_TEST/profiles/opaque-patient-key.json"
    payload = {"patient_id": "DEMO_PATIENT_01", "hla": [{"allele": "HLA-A*02:01"}]}

    service.upload_phi_json(payload, key)
    stored = (tmp_path / key).read_text(encoding="utf-8")

    assert stored.startswith("CFPHI1:")
    assert "DEMO_PATIENT_01" not in stored
    assert service.download_phi_json(key) == payload


def test_patient_object_phi_read_rejects_plaintext_fallback(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path, "development")
    key = "projects/PRJ_TEST/profiles/legacy.json"
    service.upload_json({"patient_id": "PLAINTEXT"}, key)

    with pytest.raises(ValueError, match="Plaintext or unsupported"):
        service.download_phi_json(key)

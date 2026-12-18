"""Tests for security helpers and local-storage path confinement."""

from pathlib import Path

import pytest

from barekat_cell_therapy.core.config import get_settings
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


def test_local_storage_rejects_path_traversal(tmp_path, monkeypatch):
    from barekat_cell_therapy.core.storage import StorageService

    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_dir", str(tmp_path))
    storage = StorageService()

    safe_path = Path(storage._write_local(b"safe", "profiles/PATIENT_01.json"))
    assert safe_path.is_relative_to(tmp_path.resolve())
    assert safe_path.read_bytes() == b"safe"

    with pytest.raises(ValueError, match="Unsafe object key"):
        storage._write_local(b"bad", "../escaped.json")
    with pytest.raises(ValueError, match="Unsafe object key"):
        storage._write_local(b"bad", r"..\\..\\escaped.json")


def test_local_storage_blocks_traversal_on_read(tmp_path, monkeypatch):
    from barekat_cell_therapy.core.storage import StorageService

    storage_root = tmp_path / "storage"
    storage_root.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("canary", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_dir", str(storage_root))
    storage = StorageService()

    stored = storage._write_local(b"inside", "profiles/SAFE_01.json")
    assert storage.download_bytes("profiles/SAFE_01.json") == b"inside"
    assert Path(stored).is_relative_to(storage_root.resolve())
    with pytest.raises(ValueError, match="Unsafe object key"):
        storage.download_bytes("../outside.json")

"""Tests for restoration of the archived historical CellForge v2 artifact."""
from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest

from scripts.restore_legacy_v2_artifact import (
    EXPECTED_SHA256,
    restore_artifact,
)

ARCHIVE = Path("data/models/archive/response_predictor_v2.pkl.b64")


def test_repository_archive_restores_exact_hash_verified_model(tmp_path):
    output = tmp_path / "response_predictor_v2.pkl"
    result = restore_artifact(ARCHIVE, output)
    assert result["hash_verified"] is True
    assert result["deserialized"] is False
    assert result["model_status"] == "research_only"
    assert result["clinical_use_allowed"] is False
    assert hashlib.sha256(output.read_bytes()).hexdigest() == EXPECTED_SHA256


def test_restore_refuses_to_overwrite_existing_model_by_default(tmp_path):
    source = ARCHIVE
    output = tmp_path / "response_predictor_v2.pkl"
    output.write_bytes(b"existing file")
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        restore_artifact(source, output)
    assert output.read_bytes() == b"existing file"


def test_restore_rejects_corrupted_base64_envelope(tmp_path):
    source = tmp_path / "bad.pkl.b64"
    output = tmp_path / "response_predictor_v2.pkl"
    original = base64.b64decode("".join(ARCHIVE.read_text(encoding="ascii").split()))
    corrupted = bytearray(original)
    corrupted[-1] ^= 0x01
    source.write_text(base64.b64encode(corrupted).decode("ascii"), encoding="ascii")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        restore_artifact(source, output)
    assert not output.exists()


def test_restore_rejects_invalid_base64(tmp_path):
    source = tmp_path / "bad.pkl.b64"
    source.write_text("not!base64", encoding="ascii")
    with pytest.raises(ValueError, match="valid base64"):
        restore_artifact(source, tmp_path / "model.pkl")

"""Artifact integrity checks before loading executable model bundles."""

import hashlib
from types import SimpleNamespace

import pytest

from barekat_cell_therapy.ml import predictor


def test_staging_model_is_loaded_only_when_sha256_matches_registry(tmp_path, monkeypatch):
    model_path = tmp_path / "response_predictor_v2.pkl"
    model_bytes = b"trusted-model-artifact-placeholder"
    model_path.write_bytes(model_bytes)
    digest = hashlib.sha256(model_bytes).hexdigest()

    monkeypatch.setattr(
        predictor, "get_settings",
        lambda: SimpleNamespace(
            app_env="staging",
            model_path=str(tmp_path),
            response_model="response_predictor_v2.pkl",
            model_artifact_sha256=digest,
        ),
    )
    monkeypatch.setattr(
        predictor, "load_registry",
        lambda: {"versions": [{
            "version": "v2",
            "file": "response_predictor_v2.pkl",
            "artifact_sha256": digest,
        }]},
    )
    loaded = []
    def load_verified_stream(stream):
        assert stream.read() == model_bytes
        loaded.append(stream)
        return {"ok": True}
    monkeypatch.setattr(predictor.joblib, "load", load_verified_stream)
    predictor.load_response_model.cache_clear()
    try:
        assert predictor.load_response_model() == {"ok": True}
        assert len(loaded) == 1
    finally:
        predictor.load_response_model.cache_clear()


def test_staging_model_hash_mismatch_blocks_joblib_deserialization(tmp_path, monkeypatch):
    model_path = tmp_path / "response_predictor_v2.pkl"
    model_path.write_bytes(b"tampered-model-artifact")
    monkeypatch.setattr(
        predictor, "get_settings",
        lambda: SimpleNamespace(
            app_env="staging",
            model_path=str(tmp_path),
            response_model="response_predictor_v2.pkl",
            model_artifact_sha256="0" * 64,
        ),
    )
    monkeypatch.setattr(
        predictor, "load_registry",
        lambda: {"versions": [{
            "version": "v2",
            "file": "response_predictor_v2.pkl",
            "artifact_sha256": "0" * 64,
        }]},
    )
    loaded = []
    monkeypatch.setattr(predictor.joblib, "load", lambda path: loaded.append(path))
    predictor.load_response_model.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="SHA-256"):
            predictor.load_response_model()
        assert loaded == []
    finally:
        predictor.load_response_model.cache_clear()


def test_staging_model_without_registry_digest_is_rejected(tmp_path, monkeypatch):
    model_path = tmp_path / "response_predictor_v2.pkl"
    model_path.write_bytes(b"unverified")
    pin = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        predictor, "get_settings",
        lambda: SimpleNamespace(
            app_env="staging",
            model_path=str(tmp_path),
            response_model="response_predictor_v2.pkl",
            model_artifact_sha256=pin,
        ),
    )
    monkeypatch.setattr(predictor, "load_registry", lambda: {"versions": [{
        "version": "v2", "file": "response_predictor_v2.pkl"
    }]})
    predictor.load_response_model.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="integrity record"):
            predictor.load_response_model()
    finally:
        predictor.load_response_model.cache_clear()


def test_staging_model_without_protected_deployment_pin_is_rejected(tmp_path, monkeypatch):
    model_path = tmp_path / "response_predictor_v2.pkl"
    model_path.write_bytes(b"valid-looking-model-bytes")
    monkeypatch.setattr(
        predictor, "get_settings",
        lambda: SimpleNamespace(
            app_env="staging",
            model_path=str(tmp_path),
            response_model="response_predictor_v2.pkl",
            model_artifact_sha256="",
        ),
    )
    monkeypatch.setattr(
        predictor, "load_registry",
        lambda: {"versions": [{
            "version": "v2",
            "file": "response_predictor_v2.pkl",
            "artifact_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
        }]},
    )
    loaded = []
    monkeypatch.setattr(predictor.joblib, "load", lambda path: loaded.append(path))
    predictor.load_response_model.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="MODEL_ARTIFACT_SHA256"):
            predictor.load_response_model()
        assert loaded == []
    finally:
        predictor.load_response_model.cache_clear()

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from barekat_cell_therapy.ml import predictor
from barekat_cell_therapy.ml.registry import load_registry, register_model
from barekat_cell_therapy.pipeline.simulation import ModelNotApprovedError, simulate_therapy


def test_model_training_registers_candidate_not_production(tmp_path: Path) -> None:
    registry = register_model(
        version="v1",
        file="response_predictor_v1.pkl",
        metrics={
            "evidence_status": "internal_holdout_only",
            "independent_validation_passed": False,
        },
        model_dir=tmp_path,
    )

    assert registry["production_version"] is None
    assert registry["versions"][0]["status"] == "candidate"
    assert registry["versions"][0]["clinical_use_authorized"] is False
    assert registry["versions"][0]["independent_validation_passed"] is False


def test_registry_refuses_promotion_without_hashed_independent_validation(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="independently validated report"):
        register_model(
            version="v1",
            file="response_predictor_v1.pkl",
            metrics={
                "independent_validation_passed": False,
                "independent_validation_report_sha256": None,
            },
            promote=True,
            model_dir=tmp_path,
        )

    assert load_registry(tmp_path)["production_version"] is None


def test_production_predictor_never_loads_candidate_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = {
        "production_version": None,
        "versions": [
            {
                "version": "v1",
                "file": "response_predictor_v1.pkl",
                "status": "candidate",
                "created_at": "2026-12-15T00:00:00+00:00",
            }
        ],
    }
    (tmp_path / "registry.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    monkeypatch.setattr(
        predictor,
        "get_settings",
        lambda: SimpleNamespace(
            model_path=str(tmp_path),
            response_model="response_predictor_v1.pkl",
            pipeline_mode="production",
        ),
    )
    predictor.load_response_model.cache_clear()
    try:
        assert predictor.load_response_model() is None
    finally:
        predictor.load_response_model.cache_clear()


def test_production_simulation_fails_without_approved_response_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "barekat_cell_therapy.pipeline.simulation.get_settings",
        lambda: SimpleNamespace(
            pipeline_mode="production",
            simulation_horizon_days=90,
        ),
    )
    monkeypatch.setattr(
        "barekat_cell_therapy.pipeline.simulation.predict_response",
        lambda *_args, **_kwargs: None,
    )

    with pytest.raises(ModelNotApprovedError, match="independently validated"):
        simulate_therapy(
            patient_id="RESEARCH_TEST_001",
            design_id="DESIGN_TEST_001",
            target_antigen="CD19",
            car_version="CARv3",
            antigen_expression={"CD19": 80.0},
            hla_profile={},
        )



def test_model_promotion_requires_existing_report_and_hash_bound_artifact(
    tmp_path: Path,
) -> None:
    import hashlib

    report = tmp_path / "independent-validation.json"
    report.write_text('{"external_validation": "passed"}', encoding="utf-8")
    report_hash = hashlib.sha256(report.read_bytes()).hexdigest()
    metrics = {
        "independent_validation_passed": True,
        "independent_validation_report_sha256": report_hash,
    }

    with pytest.raises(ValueError, match="model artifact is missing"):
        register_model(
            version="v1",
            file="missing.pkl",
            metrics=metrics,
            promote=True,
            model_dir=tmp_path,
            independent_validation_report_file=report.name,
        )

    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"approved model test bytes")
    registry = register_model(
        version="v1",
        file="model.pkl",
        metrics=metrics,
        promote=True,
        model_dir=tmp_path,
        independent_validation_report_file=report.name,
    )
    entry = registry["versions"][0]
    assert registry["production_version"] == "v1"
    assert entry["status"] == "production"
    assert len(entry["model_file_sha256"]) == 64
    assert entry["independent_validation_report_sha256"] == report_hash
    assert entry["independent_validation_report_file"] == report.name


def test_model_promotion_rejects_a_forged_validation_hash(tmp_path: Path) -> None:
    report = tmp_path / "independent-validation.json"
    report.write_text('{"external_validation": "failed"}', encoding="utf-8")
    metrics = {
        "independent_validation_passed": True,
        "independent_validation_report_sha256": "a" * 64,
    }
    model = tmp_path / "model.pkl"
    model.write_bytes(b"model bytes")

    with pytest.raises(ValueError, match="actual SHA-256"):
        register_model(
            version="v1",
            file=model.name,
            metrics=metrics,
            promote=True,
            model_dir=tmp_path,
            independent_validation_report_file=report.name,
        )



def test_production_predictor_rejects_artifact_hash_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "response_predictor_v1.pkl"
    model_path.write_bytes(b"tampered model artifact")
    report_path = tmp_path / "independent-validation.json"
    report_path.write_text('{"external_validation": "passed"}', encoding="utf-8")
    report_hash = hashlib.sha256(report_path.read_bytes()).hexdigest()
    registry = {
        "production_version": "v1",
        "versions": [
            {
                "version": "v1",
                "file": "response_predictor_v1.pkl",
                "status": "production",
                "independent_validation_passed": True,
                "model_file_sha256": "0" * 64,
                "independent_validation_report_file": report_path.name,
                "independent_validation_report_sha256": report_hash,
                "metrics": {
                    "independent_validation_report_sha256": report_hash,
                },
            }
        ],
    }
    (tmp_path / "registry.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    monkeypatch.setattr(
        predictor,
        "get_settings",
        lambda: SimpleNamespace(
            model_path=str(tmp_path),
            response_model="response_predictor_v1.pkl",
            pipeline_mode="production",
        ),
    )
    predictor.load_response_model.cache_clear()
    try:
        assert predictor.load_response_model() is None
    finally:
        predictor.load_response_model.cache_clear()

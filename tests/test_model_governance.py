from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from barekat_cell_therapy.ml import predictor
from barekat_cell_therapy.ml.registry import load_registry, register_model
from barekat_cell_therapy.pipeline.simulation import ModelNotApprovedError, simulate_therapy


def _valid_external_report() -> dict:
    metric_names = (
        "roc_auc",
        "average_precision",
        "balanced_accuracy",
        "brier_score",
        "sensitivity",
        "specificity",
    )
    return {
        "schema_version": 1,
        "validation_scope": "independent_external",
        "validation_status": "PASS",
        "training_cohort_accession": "GSE267097",
        "validation_cohort_accession": "GSE325315_COHORT_3",
        "patient_overlap_check": "PASS",
        "patient_overlap_count": 0,
        "feature_selection_on_validation_cohort": False,
        "threshold_prespecified": True,
        "acceptance_criteria_pre_registered": True,
        "endpoint_definition": "Prespecified binary response at the declared follow-up timepoint.",
        "cohort_counts": {
            "n_patients": 35,
            "n_positive": 20,
            "n_negative": 15,
        },
        "metrics": {name: 0.75 for name in metric_names},
        "confidence_intervals_95": {name: [0.60, 0.85] for name in metric_names},
        "data_manifest_sha256": "b" * 64,
        "code_commit_sha": "c" * 40,
        "clinical_use": False,
    }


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
    with pytest.raises(ValueError, match="Production model promotion is disabled"):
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
    monkeypatch.setattr(predictor, "PRODUCTION_MODEL_RELEASE_ENABLED", True)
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



def test_model_promotion_is_blocked_even_with_hash_bound_report(
    tmp_path: Path,
) -> None:
    report = tmp_path / "independent-validation.json"
    report.write_text(json.dumps(_valid_external_report()), encoding="utf-8")
    report_hash = hashlib.sha256(report.read_bytes()).hexdigest()
    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"model bytes")

    with pytest.raises(ValueError, match="Production model promotion is disabled"):
        register_model(
            version="v1",
            file=artifact.name,
            metrics={
                "independent_validation_passed": True,
                "independent_validation_report_sha256": report_hash,
            },
            promote=True,
            model_dir=tmp_path,
            independent_validation_report_file=report.name,
        )

    assert load_registry(tmp_path)["production_version"] is None


def test_validation_report_hash_mismatch_is_rejected(tmp_path: Path) -> None:
    from barekat_cell_therapy.ml.registry import _validate_external_report

    report = tmp_path / "independent-validation.json"
    report.write_text(
        json.dumps(_valid_external_report()), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="actual SHA-256"):
        _validate_external_report(report, "a" * 64)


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
    monkeypatch.setattr(predictor, "PRODUCTION_MODEL_RELEASE_ENABLED", True)
    predictor.load_response_model.cache_clear()
    try:
        assert predictor.load_response_model() is None
    finally:
        predictor.load_response_model.cache_clear()


def test_production_predictor_rejects_self_attested_release_even_with_matching_hashes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "response_predictor_v1.pkl"
    model_path.write_bytes(b"model bytes")
    report_path = tmp_path / "independent-validation.json"
    report_path.write_text(
        json.dumps(_valid_external_report()), encoding="utf-8"
    )
    model_hash = hashlib.sha256(model_path.read_bytes()).hexdigest()
    report_hash = hashlib.sha256(report_path.read_bytes()).hexdigest()
    registry = {
        "production_version": "v1",
        "versions": [
            {
                "version": "v1",
                "file": model_path.name,
                "status": "production",
                "independent_validation_passed": True,
                "model_file_sha256": model_hash,
                "independent_validation_report_file": report_path.name,
                "independent_validation_report_sha256": report_hash,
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

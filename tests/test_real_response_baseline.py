from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from train_real_response_baseline import (  # noqa: E402
    DEFAULT_DATA,
    evaluate_leave_one_patient_out,
    load_gse267097,
    run_research_baseline,
)


def test_gse267097_source_exclusions_and_labels_are_reproducible() -> None:
    features, labels, metadata = load_gse267097(DEFAULT_DATA)

    assert metadata["raw_records"] == 58
    assert metadata["raw_unique_patients"] == 58
    assert metadata["excluded_records"] == 6
    assert metadata["analysis_records"] == 52
    assert metadata["analysis_outcome_counts"] == {"R": 38, "NR": 14}
    assert len(features) == len(labels) == 52
    assert labels.value_counts().to_dict() == {1: 38, 0: 14}
    assert features.shape[1] == 25
    assert "Patient_ID" not in features.columns
    assert "response_1m_or_3m" not in features.columns
    assert features.select_dtypes(exclude="number").empty


def test_research_baseline_is_patient_level_and_never_claims_external_validation() -> None:
    features, labels, _ = load_gse267097(DEFAULT_DATA)
    report, probabilities = evaluate_leave_one_patient_out(
        features, labels, bootstrap_iterations=100
    )

    assert report["evaluation"] == "leave_one_patient_out_internal_only"
    assert report["patient_count"] == 52
    assert report["external_validation"] == "not_performed"
    assert report["clinical_use"] is False
    assert len(probabilities) == 52
    assert all(0.0 <= value <= 1.0 for value in probabilities)


def test_research_baseline_persists_hash_linked_oof_predictions_and_candidate(
    tmp_path: Path,
) -> None:
    result = run_research_baseline(
        data_path=DEFAULT_DATA,
        output_dir=tmp_path,
        bootstrap_iterations=100,
        save_model=True,
    )

    prediction_path = tmp_path / "gse267097_lopo_predictions.csv"
    report_path = tmp_path / "gse267097_research_baseline_report.json"
    model_path = tmp_path / "gse267097_response_baseline.joblib"
    manifest_path = tmp_path / "gse267097_artifact_manifest.json"
    assert prediction_path.is_file()
    assert report_path.is_file()
    assert model_path.is_file()
    assert manifest_path.is_file()

    predictions = pd.read_csv(prediction_path)
    assert len(predictions) == 52
    assert predictions["Patient_ID"].nunique() == 52
    assert set(predictions["observed_response"]) == {"R", "NR"}
    assert predictions["probability_R"].between(0.0, 1.0).all()

    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved_report["cohort"]["source_file_sha256"]
    assert saved_report["cohort"]["script_sha256"]
    assert saved_report["prediction_artifact"]["sha256"] == hashlib.sha256(
        prediction_path.read_bytes()
    ).hexdigest()
    assert saved_report["metrics"]["external_validation"] == "not_performed"
    assert saved_report["clinical_use"] is False
    assert saved_report["model_scope"] == "research_only"
    assert saved_report["runtime"]["scikit_learn_version"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["clinical_use"] is False
    assert manifest["artifacts"]["source_data"]["sha256"] == (
        saved_report["cohort"]["source_file_sha256"]
    )
    assert manifest["artifacts"]["analysis_script"]["sha256"] == (
        saved_report["cohort"]["script_sha256"]
    )
    assert manifest["artifacts"]["patient_level_oof_predictions"]["sha256"] == (
        saved_report["prediction_artifact"]["sha256"]
    )
    assert manifest["artifacts"]["research_baseline_report"]["sha256"] == (
        hashlib.sha256(report_path.read_bytes()).hexdigest()
    )
    assert result["artifact_manifest"]["sha256"] == hashlib.sha256(
        manifest_path.read_bytes()
    ).hexdigest()

    assert result["model_artifact"]["sha256"] == hashlib.sha256(
        model_path.read_bytes()
    ).hexdigest()

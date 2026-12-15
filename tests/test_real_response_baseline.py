from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from train_real_response_baseline import (  # noqa: E402
    DEFAULT_DATA,
    evaluate_leave_one_patient_out,
    load_gse267097,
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

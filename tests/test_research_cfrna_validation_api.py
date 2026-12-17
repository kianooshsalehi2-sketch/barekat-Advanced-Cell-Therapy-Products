from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.api.routes import research


def test_gse325315_validation_endpoint_returns_aggregate_metrics_only(
    tmp_path: Path, monkeypatch
) -> None:
    report_path = tmp_path / "GSE325315_cfRNA_baseline_report.json"
    report_path.write_text(
        json.dumps(
            {
                "status": "cohort_held_out_evaluation_completed",
                "endpoint": "study-defined binary PET response",
                "data_split": {
                    "discovery_n": 56,
                    "holdout_n": 35,
                    "patient_overlap": 0,
                    "multi_site_external_validation": False,
                },
                "prespecified_signature_analysis": {
                    "scope": "research_only",
                    "clinical_use": False,
                    "signatures": {
                        "LN": {
                            "feature_count": 21,
                            "holdout_metrics": {"roc_auc": 0.8},
                        }
                    },
                },
                "model_selection": {
                    "best_C": 0.1,
                    "inner_cv_mean_roc_auc": 0.66,
                    "selected_feature_count": 8,
                },
                "holdout_metrics": {
                    "roc_auc": 0.71,
                    "average_precision": 0.82,
                    "balanced_accuracy": 0.68,
                    "brier_score": 0.19,
                },
                "follow_up_and_censoring": "not available per patient",
                "methodological_limits": ["same-institution cohort holdout"],
                "provenance": {"count_matrix_sha256": "abc123"},
                "patient_predictions": [{"patient_id": "must_not_be_returned"}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(research, "_validation_report_path", lambda: report_path)
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE325315/validation")

    assert response.status_code == 200
    payload = response.json()
    assert payload["clinical_use"] is False
    assert payload["patient_level_data_returned"] is False
    assert payload["holdout_metrics"]["roc_auc"] == 0.71
    assert payload["prespecified_signature_analysis"]["signatures"]["LN"]["holdout_metrics"]["roc_auc"] == 0.8
    assert payload["data_split"]["patient_overlap"] == 0
    assert "patient_predictions" not in payload
    assert "must_not_be_returned" not in response.text


def test_gse325315_validation_endpoint_reports_missing_artifact(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        research,
        "_validation_report_path",
        lambda: tmp_path / "missing-report.json",
    )
    client = TestClient(create_app())

    response = client.get("/api/v1/ml/research/cohorts/GSE325315/validation")

    assert response.status_code == 404
    assert "not available yet" in response.json()["detail"]

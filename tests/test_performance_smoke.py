from __future__ import annotations

import pytest

from scripts.performance_smoke import percentile, validate_payload


def test_percentile_uses_nearest_rank():
    assert percentile([5, 1, 4, 2, 3], 0.95) == 5
    assert percentile([5, 1, 4, 2, 3], 0.50) == 3


@pytest.mark.parametrize("quantile", [0, -0.1, 1.1])
def test_percentile_rejects_invalid_quantile(quantile):
    with pytest.raises(ValueError):
        percentile([1, 2, 3], quantile)


def test_aggregate_payload_must_be_research_only_and_not_expose_predictions():
    payload = {
        "product": "CellForge",
        "clinical_use": False,
        "patient_level_data_returned": False,
        "holdout_metrics": {"roc_auc": 0.61},
    }
    validate_payload(payload)


@pytest.mark.parametrize(
    "change",
    [
        {"clinical_use": True},
        {"patient_level_data_returned": True},
        {"product": "Other"},
        {"patient_predictions": []},
        {"holdout_metrics": {}},
    ],
)
def test_aggregate_payload_rejects_unsafe_or_incomplete_contract(change):
    payload = {
        "product": "CellForge",
        "clinical_use": False,
        "patient_level_data_returned": False,
        "holdout_metrics": {"roc_auc": 0.61},
    } | change
    with pytest.raises(ValueError):
        validate_payload(payload)

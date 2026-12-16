from __future__ import annotations

import pytest

from scripts.performance_smoke import _validate_target, percentile, validate_payload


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


def test_validate_target_allows_only_the_fixed_local_aggregate_route():
    parsed = _validate_target(
        "http://127.0.0.1:8000/api/v1/ml/research/cohorts/GSE325315/validation"
    )
    assert parsed.hostname == "127.0.0.1"
    assert parsed.port == 8000


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:8000/api/v1/ml/research/cohorts/GSE325315/validation",
        "http://example.com:8000/api/v1/ml/research/cohorts/GSE325315/validation",
        "http://127.0.0.1:9000/api/v1/ml/research/cohorts/GSE325315/validation",
        "http://127.0.0.1:8000/other",
        "http://user@127.0.0.1:8000/api/v1/ml/research/cohorts/GSE325315/validation",
        "http://127.0.0.1:8000/api/v1/ml/research/cohorts/GSE325315/validation?next=example.com",
    ],
)
def test_validate_target_rejects_non_local_or_unexpected_url(url):
    with pytest.raises(ValueError):
        _validate_target(url)

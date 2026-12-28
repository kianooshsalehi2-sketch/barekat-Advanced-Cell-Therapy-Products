"""Tests for locked v2 external-performance metric calculations."""
import numpy as np
import pytest

from scripts.evaluate_legacy_v2_external_cohort import (
    bootstrap_auc_interval,
    calculate_metrics,
)


def test_locked_external_metrics_report_discrimination_calibration_and_threshold():
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1] * 8)
    p = np.array([0.05, 0.15, 0.2, 0.35, 0.65, 0.75, 0.85, 0.95] * 8)
    result = calculate_metrics(y, p, threshold=0.5, n_bootstrap=400)
    assert result["n"] == 64
    assert result["roc_auc"] == pytest.approx(1.0)
    assert result["pr_auc_average_precision"] == pytest.approx(1.0)
    assert result["sensitivity_at_threshold"] == pytest.approx(1.0)
    assert result["specificity_at_threshold"] == pytest.approx(1.0)
    assert result["brier_score"] < result["prevalence_only_brier_baseline"]
    assert result["roc_auc_bootstrap_95_ci"]["status"] == "calculated"
    assert result["calibration_slope"] > 0


def test_bootstrap_auc_interval_is_reproducible():
    y = np.array([0, 1] * 30)
    p = np.linspace(0.01, 0.99, len(y))
    first = bootstrap_auc_interval(y, p, n_bootstrap=400, seed=7)
    second = bootstrap_auc_interval(y, p, n_bootstrap=400, seed=7)
    assert first == second


def test_external_metrics_reject_single_class_or_invalid_probabilities():
    with pytest.raises(ValueError, match="both response classes"):
        calculate_metrics(np.ones(20), np.linspace(0.1, 0.9, 20))
    with pytest.raises(ValueError, match="invalid response probabilities"):
        calculate_metrics(np.array([0, 1] * 10), np.full(20, 1.2))

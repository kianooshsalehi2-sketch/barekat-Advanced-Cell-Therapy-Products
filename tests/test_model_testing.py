"""Model-level regression tests; simulator-based checks are not clinical validation."""
from __future__ import annotations

import tempfile

import joblib
import numpy as np
import pytest

from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS, generate_cell_therapy_data
from barekat_cell_therapy.ml.predictor import (
    IncompleteV2FeatureSetError,
    features_from_patient,
    predict_response,
)
from barekat_cell_therapy.ml.trainer import prepare_features, train_response_model
from barekat_cell_therapy.validation.model_validation import _ece, _metrics


def _complete_inputs():
    antigens = {name: 40.0 for name in TUMOR_ANTIGENS}
    hla = {"HLA-A*02:01": 1, "HLA-DRB1*01:01": 1}
    return antigens, hla


def _fit_in_temp_dir(df):
    temp_dir = tempfile.TemporaryDirectory()
    train_response_model(df, output_dir=temp_dir.name)
    bundle = joblib.load(f"{temp_dir.name}/response_predictor_v2.pkl")
    return temp_dir, bundle["model"]


def test_invalid_antigen_inputs_are_rejected():
    antigens, hla = _complete_inputs()
    antigens["CD19"] = float("nan")
    with pytest.raises(ValueError, match="finite numeric"):
        features_from_patient(antigens, hla, "CARv1")
    antigens["CD19"] = 101.0
    with pytest.raises(ValueError, match="range"):
        features_from_patient(antigens, hla, "CARv1")
    antigens["CD19"] = 45.0
    with pytest.raises(ValueError, match="known legacy simulator"):
        features_from_patient(antigens, hla, "CARv9")


def test_invalid_hla_dosage_is_rejected():
    antigens, hla = _complete_inputs()
    hla["HLA-A*02:01"] = 3
    with pytest.raises(ValueError, match="dosage"):
        features_from_patient(antigens, hla, "CARv2")
    hla["HLA-A*02:01"] = 0.5
    with pytest.raises(ValueError, match="dosage"):
        features_from_patient(antigens, hla, "CARv2")


def test_incomplete_feature_maps_fail_closed_instead_of_zero_filling():
    with pytest.raises(IncompleteV2FeatureSetError, match="missing measured feature"):
        features_from_patient({"CD19": 45.0}, {}, "CARv3")
    antigens, hla = _complete_inputs()
    del antigens["HER2"]
    with pytest.raises(IncompleteV2FeatureSetError, match="HER2"):
        features_from_patient(antigens, hla, "CARv3")
    antigens, hla = _complete_inputs()
    del hla["HLA-DRB1*01:01"]
    with pytest.raises(IncompleteV2FeatureSetError, match="HLA-DRB1"):
        features_from_patient(antigens, hla, "CARv3")


def test_exact_v2_feature_vector_has_all_expected_finite_values():
    antigens, hla = _complete_inputs()
    features = features_from_patient(antigens, hla, "CARv3")
    assert set(features) == {
        *[f"{a}_Expression" for a in TUMOR_ANTIGENS],
        "car_efficacy", "HLA_A0201", "HLA_DRB10101",
        "max_expression", "efficacy_x_max_expr",
    }
    assert all(np.isfinite(value) for value in features.values())


class _FixedProbabilityModel:
    def predict_proba(self, X):
        p = np.full(len(X), 0.73)
        return np.column_stack([1.0 - p, p])

    def predict(self, X):
        return np.ones(len(X), dtype=int)


def test_prediction_contract_and_research_only_flags(monkeypatch):
    bundle = {
        "model": _FixedProbabilityModel(),
        "features": [
            *[f"{a}_Expression" for a in TUMOR_ANTIGENS],
            "car_efficacy", "HLA_A0201", "HLA_DRB10101",
            "max_expression", "efficacy_x_max_expr",
        ],
        "metrics": {"model_version": "v2"},
    }
    governance = {
        "clinical_use_allowed": False,
        "treatment_decision_support_allowed": False,
        "research_only": True,
        "clinical_validation_status": "not_established",
    }
    monkeypatch.setattr("barekat_cell_therapy.ml.predictor.load_response_model", lambda: bundle)
    monkeypatch.setattr("barekat_cell_therapy.ml.predictor.load_registry", lambda: {})
    monkeypatch.setattr("barekat_cell_therapy.ml.predictor.model_governance", lambda *a, **k: governance)
    settings = type("Settings", (), {"app_env": "staging"})()
    monkeypatch.setattr("barekat_cell_therapy.ml.predictor.get_settings", lambda: settings)
    antigens, hla = _complete_inputs()

    result = predict_response(antigens, hla, "CARv2")
    assert result is not None
    assert result["response_probability"] == pytest.approx(0.73)
    assert result["predicted_response"] is True
    assert result["research_only"] is True
    assert result["clinical_use_allowed"] is False
    assert result["treatment_decision_support_allowed"] is False


def test_calibration_error_on_perfect_and_miscalibrated_probabilities():
    y = np.array([0, 1] * 50)
    assert _ece(y, y.astype(float)) == pytest.approx(0.0)
    assert _ece(y, np.full(100, 0.9)) > 0.3


def test_car_subgroup_metrics_cover_all_car_types():
    df = generate_cell_therapy_data(n_patients=360, seed=2026)
    temp_dir, model = _fit_in_temp_dir(df)
    try:
        metrics = _metrics(model, df)
        assert set(metrics["subgroup_auc"]) == set(CAR_EFFICIENCY)
        assert set(metrics["subgroup_counts"]) == set(CAR_EFFICIENCY)
        assert all(metrics["subgroup_counts"][car]["n"] > 0 for car in CAR_EFFICIENCY)
        assert all(0.0 <= auc <= 1.0 for auc in metrics["subgroup_auc"].values())
        assert metrics["worst_subgroup_auc"] == min(metrics["subgroup_auc"].values())
    finally:
        temp_dir.cleanup()


def test_training_and_prediction_are_reproducible_on_seeded_simulator_data():
    train = generate_cell_therapy_data(n_patients=240, seed=17)
    probe = generate_cell_therapy_data(n_patients=40, seed=18)
    temp_a, model_a = _fit_in_temp_dir(train)
    temp_b, model_b = _fit_in_temp_dir(train)
    try:
        X_probe, _ = prepare_features(probe)
        pred_a = model_a.predict_proba(X_probe)[:, 1]
        pred_b = model_b.predict_proba(X_probe)[:, 1]
        np.testing.assert_allclose(pred_a, pred_b, rtol=0.0, atol=1e-12)
    finally:
        temp_a.cleanup()
        temp_b.cleanup()

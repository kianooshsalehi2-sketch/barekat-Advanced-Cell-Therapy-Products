"""Tests for ML explainability and predictor wiring."""

import joblib

from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.trainer import train_response_model
from barekat_cell_therapy.pipeline.simulation import simulate_therapy


def test_train_and_explain(tmp_path):
    df = generate_cell_therapy_data(n_patients=80, seed=7)
    metrics = train_response_model(df, output_dir=str(tmp_path))
    assert metrics["accuracy"] >= 0.0
    model_path = tmp_path / "response_predictor_v2.pkl"
    assert model_path.exists()
    bundle = joblib.load(model_path)
    assert bundle["metrics"]["model_version"] == "v2"
    assert bundle["metrics"]["algorithm"] == "standardized_logistic_regression"
    assert "standardscaler" in bundle["model"].named_steps
    assert "logisticregression" in bundle["model"].named_steps


def test_evaluate_model():
    df = generate_cell_therapy_data(n_patients=60, seed=3)
    result = evaluate_response_model(df, n_splits=3)
    assert "roc_auc" in result
    assert "sensitivity" in result
    assert result["n_samples"] == 60


def test_simulate_returns_research_only_output_without_clinical_narrative():
    result = simulate_therapy(
        patient_id="CT_X",
        design_id="CAR_X",
        target_antigen="CD19",
        car_version="CARv3",
        antigen_expression={"CD19": 80.0, "HER2": 10.0},
        hla_profile={"HLA-A*02:01": 1},
        seed=1,
    )
    assert result["clinical_narrative"] is None
    assert result["inference_source"] in {"ml_model_research_only", "heuristic_research_only"}
    assert result["research_only"] is True
    assert result["clinical_use_allowed"] is False
    assert result["treatment_decision_support_allowed"] is False
    assert result["validation_status"] == "not_established"
    assert "RESEARCH ONLY" in result["use_notice"]
    assert "explanation" in result

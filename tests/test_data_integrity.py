"""Tests for patient-level split integrity and predictor leakage controls."""
import pytest
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.data_audit import (
    MODEL_FEATURE_COLUMNS, audit_response_training_frame, stratified_patient_holdout,
)
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.registry import load_registry, register_model
from barekat_cell_therapy.ml.trainer import prepare_features, train_response_model


def test_synthetic_dataset_audit_and_grouped_holdout_are_clean():
    frame = generate_cell_therapy_data(n_patients=120, seed=19)
    audit = audit_response_training_frame(frame)
    assert audit["data_provenance"] == "synthetic_simulator"
    assert audit["unique_patients"] == 120
    assert audit["duplicate_patient_rows"] == 0
    assert audit["forbidden_predictors_in_model_schema"] == []
    _, labels = prepare_features(frame)
    train_idx, test_idx, split = stratified_patient_holdout(frame, labels)
    assert set(frame.iloc[train_idx]["Patient_ID"]).isdisjoint(
        set(frame.iloc[test_idx]["Patient_ID"])
    )
    assert split["train_test_patient_overlap"] == 0
    assert split["disjoint"] is True


def test_grouped_cross_validation_reports_zero_patient_overlap():
    frame = generate_cell_therapy_data(n_patients=120, seed=20)
    result = evaluate_response_model(frame, n_splits=4)
    assert result["cross_validation"]["method"] == "StratifiedGroupKFold"
    assert result["cross_validation"]["patient_overlap_count"] == 0
    assert all(fold["train_test_patient_overlap"] == 0
               for fold in result["cross_validation"]["folds"])


def test_duplicate_patient_ids_fail_closed():
    frame = generate_cell_therapy_data(n_patients=80, seed=5)
    frame.loc[1, "Patient_ID"] = frame.loc[0, "Patient_ID"]
    with pytest.raises(ValueError, match="Duplicate Patient_ID"):
        audit_response_training_frame(frame)


def test_missing_or_non_binary_labels_fail_closed():
    frame = generate_cell_therapy_data(n_patients=80, seed=6)
    frame.loc[0, "Treatment_Response"] = 2
    with pytest.raises(ValueError, match="binary labels"):
        audit_response_training_frame(frame)


def test_non_finite_or_out_of_range_features_fail_closed():
    frame = generate_cell_therapy_data(n_patients=80, seed=7)
    frame.loc[0, "CD19_Expression"] = float("nan")
    with pytest.raises(ValueError, match="non-finite"):
        prepare_features(frame)
    frame = generate_cell_therapy_data(n_patients=80, seed=8)
    frame.loc[0, "HER2_Expression"] = 101
    with pytest.raises(ValueError, match="0-100"):
        audit_response_training_frame(frame)


def test_unknown_car_product_fails_closed():
    frame = generate_cell_therapy_data(n_patients=80, seed=9)
    frame.loc[0, "CAR_Type"] = "unknown-product"
    with pytest.raises(ValueError, match="unsupported product"):
        audit_response_training_frame(frame)


def test_outcome_and_post_treatment_columns_are_never_model_features():
    frame = generate_cell_therapy_data(n_patients=80, seed=10)
    X, _ = prepare_features(frame)
    assert list(X.columns) == MODEL_FEATURE_COLUMNS
    assert "Treatment_Response" not in X
    assert "Response_Probability" not in X
    assert "CRS_Grade" not in X
    assert "Neurological_Toxicity" not in X
    assert not any(c.startswith("Response_Day_") for c in X.columns)


def test_synthetic_training_is_never_promoted_to_production(tmp_path):
    frame = generate_cell_therapy_data(n_patients=100, seed=21)
    metrics = train_response_model(frame, output_dir=str(tmp_path))
    registry = load_registry(tmp_path)
    assert metrics["data_provenance"] == "synthetic_simulator"
    assert metrics["independent_validation_passed"] is False
    assert metrics["artifact_fit_scope"].startswith("refit on the full")
    assert registry["production_version"] is None
    assert registry["versions"][0]["status"] == "research_only"


def test_registry_blocks_unsupported_production_promotion(tmp_path):
    with pytest.raises(ValueError, match="independent validation"):
        register_model(
            version="v-test",
            file="model.pkl",
            metrics={
                "data_provenance": "real_research",
                "independent_validation_passed": False,
            },
            promote=True,
            model_dir=tmp_path,
        )



def test_synthetic_provenance_cannot_be_promoted_even_with_flag(tmp_path):
    with pytest.raises(ValueError, match="real_research"):
        register_model(
            version="v-test",
            file="model.pkl",
            metrics={
                "data_provenance": "synthetic_simulator",
                "independent_validation_passed": True,
            },
            promote=True,
            model_dir=tmp_path,
        )


@pytest.mark.parametrize("version", ["v2", "V2", " V2 "])
def test_v2_is_locked_to_research_only_even_with_claimed_approvals(tmp_path, version):
    with pytest.raises(ValueError, match="locked to research_only"):
        register_model(
            version=version,
            file="response_predictor_v2.pkl",
            metrics={
                "data_provenance": "real_research",
                "independent_validation_passed": True,
                "feature_schema_compatibility_passed": True,
                "clinical_endpoint_validation_passed": True,
                "crs_icans_icaht_validation_passed": True,
                "clinical_safety_review_passed": True,
                "human_factors_validation_passed": True,
                "regulatory_review_passed": True,
                "governance_approval_reference": "TEST-APPROVAL",
            },
            promote=True,
            model_dir=tmp_path,
        )


def test_v2_stays_research_only_even_with_real_research_provenance(tmp_path):
    registry = register_model(
        version="v2",
        file="response_predictor_v2.pkl",
        metrics={"data_provenance": "real_research", "independent_validation_passed": False},
        promote=False,
        model_dir=tmp_path,
    )
    entry = next(item for item in registry["versions"] if item["version"] == "v2")
    assert entry["status"] == "research_only"
    assert entry["metrics"]["research_only"] is True
    assert entry["metrics"]["clinical_use_allowed"] is False
    assert entry["metrics"]["treatment_decision_support_allowed"] is False
    assert entry["metrics"]["production_eligible"] is False
    assert registry["production_version"] is None

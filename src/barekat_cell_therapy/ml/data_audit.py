"""Strict data-quality and leakage controls for the patient-level response model."""
from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS

MODEL_FEATURE_COLUMNS = [
    *[f"{ag}_Expression" for ag in TUMOR_ANTIGENS],
    "car_efficacy", "HLA_A0201", "HLA_DRB10101", "max_expression", "efficacy_x_max_expr",
]
HLA_SOURCE_COLUMNS = ["HLA_A_0201", "HLA_DRB1_0101"]
LEAKAGE_OR_POST_OUTCOME_COLUMNS = {
    "Treatment_Response", "Response_Probability", "CRS_Grade",
    "Neurological_Toxicity", "Best_Target_Antigen",
}

def audit_response_training_frame(frame: pd.DataFrame) -> dict:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("Training data must be a non-empty pandas DataFrame")
    if frame.columns.duplicated().any():
        raise ValueError("Training data contains duplicate column names")
    required = {"Patient_ID", "CAR_Type", "Treatment_Response",
                *[f"{ag}_Expression" for ag in TUMOR_ANTIGENS], *HLA_SOURCE_COLUMNS}
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise ValueError(f"Training data is missing required pre-treatment columns: {missing}")
    ids = frame["Patient_ID"].astype("string").str.strip()
    if ids.isna().any() or ids.eq("").any():
        raise ValueError("Patient_ID must be present and non-empty for every row")
    duplicate_count = int(ids.duplicated(keep=False).sum())
    if duplicate_count:
        raise ValueError(
            f"Duplicate Patient_ID values detected ({duplicate_count} rows); "
            "resolve repeated samples or aggregate to one patient-level record before training"
        )
    labels = pd.to_numeric(frame["Treatment_Response"], errors="coerce")
    if labels.isna().any() or not set(labels.unique()).issubset({0, 1}):
        raise ValueError("Treatment_Response must contain only non-missing binary labels 0 and 1")
    if labels.nunique() != 2:
        raise ValueError("Training data must contain both Treatment_Response classes")
    car_types = frame["CAR_Type"].astype("string")
    if car_types.isna().any() or not set(car_types.unique()).issubset(CAR_EFFICIENCY):
        raise ValueError("CAR_Type contains missing or unsupported product labels")
    antigen_columns = [f"{ag}_Expression" for ag in TUMOR_ANTIGENS]
    numeric_columns = antigen_columns + HLA_SOURCE_COLUMNS
    numeric = frame[numeric_columns].apply(pd.to_numeric, errors="coerce")
    values = numeric.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Pre-treatment antigen/HLA features contain missing or non-finite values")
    antigen_values = numeric[antigen_columns].to_numpy(dtype=float)
    if ((antigen_values < 0) | (antigen_values > 100)).any():
        raise ValueError("Tumor-antigen expression values must be within the 0-100 range")
    hla_values = numeric[HLA_SOURCE_COLUMNS].to_numpy(dtype=float)
    if not np.isin(hla_values, [0, 1, 2]).all():
        raise ValueError("HLA copy-count features must be encoded as 0, 1 or 2")
    forbidden = sorted(
        set(MODEL_FEATURE_COLUMNS).intersection(LEAKAGE_OR_POST_OUTCOME_COLUMNS)
        | {c for c in MODEL_FEATURE_COLUMNS if c.startswith("Response_Day_")}
    )
    if forbidden:
        raise ValueError(f"Model feature schema contains outcome leakage: {forbidden}")
    excluded = sorted(
        c for c in frame.columns
        if c in LEAKAGE_OR_POST_OUTCOME_COLUMNS or c.startswith("Response_Day_")
    )
    return {
        "row_grain": "one row per unique patient",
        "rows": int(len(frame)),
        "unique_patients": int(ids.nunique()),
        "duplicate_patient_rows": duplicate_count,
        "duplicate_full_rows": int(frame.duplicated().sum()),
        "patient_id_missing_or_blank": 0,
        "label_column": "Treatment_Response",
        "label_encoding": {"non_responder": 0, "responder": 1},
        "label_counts": {"non_responder": int((labels == 0).sum()),
                         "responder": int((labels == 1).sum())},
        "car_type_counts": {str(k): int(v) for k, v in car_types.value_counts().sort_index().items()},
        "validated_pre_treatment_columns": numeric_columns + ["CAR_Type"],
        "model_feature_columns": MODEL_FEATURE_COLUMNS,
        "outcome_or_post_outcome_columns_present_but_excluded": excluded,
        "forbidden_predictors_in_model_schema": forbidden,
        "numeric_finite_check": "pass",
        "antigen_range_check": "pass (0-100)",
        "hla_encoding_check": "pass (0, 1, 2)",
        "data_provenance": str(frame.attrs.get("data_provenance", "unknown")),
        "generator": frame.attrs.get("generator"),
        "generator_seed": frame.attrs.get("generator_seed"),
        "source_file_sha256": frame.attrs.get("source_file_sha256"),
    }

def stratified_patient_holdout(
    frame: pd.DataFrame, labels: pd.Series, n_splits: int = 4, random_state: int = 42
) -> tuple[np.ndarray, np.ndarray, dict]:
    if "Patient_ID" not in frame.columns:
        raise ValueError("Patient_ID is required for grouped data splitting")
    if n_splits < 2:
        raise ValueError("n_splits must be at least 2")
    groups = frame["Patient_ID"].astype("string").str.strip()
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
    train_idx, test_idx = next(splitter.split(frame, labels, groups=groups))
    train_ids = set(groups.iloc[train_idx].tolist())
    test_ids = set(groups.iloc[test_idx].tolist())
    overlap = train_ids.intersection(test_ids)
    if overlap:
        raise RuntimeError("Patient-level leakage detected between training and holdout groups")
    y = pd.Series(labels)
    if set(y.iloc[train_idx].unique()) != {0, 1}:
        raise ValueError("Grouped training partition does not contain both outcome classes")
    if set(y.iloc[test_idx].unique()) != {0, 1}:
        raise ValueError("Grouped holdout partition does not contain both outcome classes")
    return train_idx, test_idx, {
        "method": "StratifiedGroupKFold holdout (first of four folds)",
        "group_unit": "Patient_ID", "n_splits": n_splits,
        "train_rows": int(len(train_idx)), "test_rows": int(len(test_idx)),
        "train_unique_patients": int(len(train_ids)), "test_unique_patients": int(len(test_ids)),
        "train_test_patient_overlap": int(len(overlap)),
        "train_label_counts": {"0": int((y.iloc[train_idx] == 0).sum()),
                               "1": int((y.iloc[train_idx] == 1).sum())},
        "test_label_counts": {"0": int((y.iloc[test_idx] == 0).sum()),
                              "1": int((y.iloc[test_idx] == 1).sum())},
        "disjoint": True,
    }
}
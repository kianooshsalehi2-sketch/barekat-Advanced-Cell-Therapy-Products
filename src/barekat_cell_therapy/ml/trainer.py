"""Train the therapeutic response prediction model."""
from __future__ import annotations
from pathlib import Path
from inspect import signature
import joblib
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS
from barekat_cell_therapy.ml.data_audit import (
    MODEL_FEATURE_COLUMNS, audit_response_training_frame, stratified_patient_holdout,
)
FEATURE_COLUMNS = MODEL_FEATURE_COLUMNS


def add_derived_features(X: pd.DataFrame) -> pd.DataFrame:
    X = X.copy()
    antigen_columns = [f"{antigen}_Expression" for antigen in TUMOR_ANTIGENS]
    X["max_expression"] = X[antigen_columns].max(axis=1)
    X["efficacy_x_max_expr"] = X["car_efficacy"] * X["max_expression"] / 100.0
    return X


def build_response_estimator():
    # scikit-learn 1.10+ deprecates C in favor of alpha; retain older-version support.
    parameters = signature(LogisticRegression).parameters
    regularization_parameter = "alpha" if "alpha" in parameters else "C"
    estimator_kwargs = {
        regularization_parameter: 1.0,
        "max_iter": 2000,
        "solver": "lbfgs",
        "random_state": 42,
    }
    return make_pipeline(StandardScaler(), LogisticRegression(**estimator_kwargs))


def _prepare_features_validated(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    X = pd.DataFrame(index=df.index)
    for antigen in TUMOR_ANTIGENS:
        X[f"{antigen}_Expression"] = pd.to_numeric(df[f"{antigen}_Expression"], errors="raise")
    X["car_efficacy"] = df["CAR_Type"].map(CAR_EFFICIENCY).astype(float)
    X["HLA_A0201"] = pd.to_numeric(df["HLA_A_0201"], errors="raise").astype(float)
    X["HLA_DRB10101"] = pd.to_numeric(df["HLA_DRB1_0101"], errors="raise").astype(float)
    X = add_derived_features(X)
    y = pd.to_numeric(df["Treatment_Response"], errors="raise").astype(int)
    return X[FEATURE_COLUMNS], y


def prepare_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    audit_response_training_frame(df)
    return _prepare_features_validated(df)


def train_response_model(
    df: pd.DataFrame, output_dir: str | None = None, data_provenance: str | None = None
) -> dict:
    settings = get_settings()
    out = Path(output_dir or settings.model_path)
    out.mkdir(parents=True, exist_ok=True)
    audit = audit_response_training_frame(df)
    provenance = data_provenance or audit["data_provenance"]
    if provenance not in {"synthetic_simulator", "real_research", "unknown"}:
        raise ValueError("data_provenance must be synthetic_simulator, real_research or unknown")
    X, y = _prepare_features_validated(df)
    train_idx, test_idx, split_audit = stratified_patient_holdout(df, y)
    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]
    model = build_response_estimator()
    model.fit(X_train, y_train)
    preds = model.predict(X_test)
    proba = model.predict_proba(X_test)[:, 1]
    metrics = {
        "accuracy": round(float(accuracy_score(y_test, preds)), 4),
        "f1_score": round(float(f1_score(y_test, preds)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        "n_train": int(len(X_train)), "n_test": int(len(X_test)),
        "feature_columns": FEATURE_COLUMNS, "model_version": "v2",
        "algorithm": "standardized_logistic_regression", "data_provenance": provenance,
        "validation_scope": (
            "synthetic engineering smoke-test only; not biological or clinical validation"
            if provenance == "synthetic_simulator"
            else "research candidate; independent validation and approval not established"
        ),
        "independent_validation_passed": False,
        "data_audit": {**audit, "data_provenance": provenance},
        "split_audit": split_audit,
        "artifact_fit_scope": "refit on the full development cohort after held-out metrics were recorded",
    }
    # Held-out metrics are calculated above and never recomputed on the refitted artifact.
    model.fit(X, y)
    model_path = out / settings.response_model
    joblib.dump({"model": model, "features": FEATURE_COLUMNS, "metrics": metrics}, model_path)
    from barekat_cell_therapy.ml.registry import register_model
    register_model(
        version="v2", file=settings.response_model,
        metrics={k: v for k, v in metrics.items() if k != "feature_columns"},
        algorithm="standardized_logistic_regression", promote=False, model_dir=out,
    )
    from barekat_cell_therapy.ml.predictor import load_response_model
    load_response_model.cache_clear()
    return metrics

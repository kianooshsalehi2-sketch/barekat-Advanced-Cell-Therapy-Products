"""Train the therapeutic response prediction model."""

from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS


FEATURE_COLUMNS = [
    *[f"{ag}_Expression" for ag in TUMOR_ANTIGENS],
    "car_efficacy",
    "HLA_A0201",
    "HLA_DRB10101",
    "max_expression",
    "efficacy_x_max_expr",
]


def add_derived_features(X: pd.DataFrame) -> pd.DataFrame:
    """Add domain features used by the response model.

    The max-expression and CAR-weighted expression terms encode the dominant
    monotone signal in the input schema without using outcome-derived columns.
    """
    ag = [f"{a}_Expression" for a in TUMOR_ANTIGENS]
    X["max_expression"] = X[ag].max(axis=1)
    X["efficacy_x_max_expr"] = X["car_efficacy"] * X["max_expression"] / 100.0
    return X


def build_response_estimator():
    """Create the versioned response estimator used in training and evaluation.

    A standardized, regularized logistic model is preferred to the previous
    random forest because it generalizes more consistently under the tested
    antigen-density and CAR-mix shift, while retaining calibrated probabilities.
    """
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(
            C=1.0,
            max_iter=2000,
            solver="lbfgs",
            random_state=42,
        ),
    )


def prepare_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    X = pd.DataFrame()
    for ag in TUMOR_ANTIGENS:
        col = f"{ag}_Expression"
        X[col] = df[col] if col in df.columns else 0.0

    X["car_efficacy"] = df["CAR_Type"].map(CAR_EFFICIENCY).fillna(0.7)
    X["HLA_A0201"] = df["HLA_A_0201"] if "HLA_A_0201" in df.columns else 0
    X["HLA_DRB10101"] = df["HLA_DRB1_0101"] if "HLA_DRB1_0101" in df.columns else 0
    X = add_derived_features(X)
    y = df["Treatment_Response"]
    return X, y


def train_response_model(df: pd.DataFrame, output_dir: str | None = None) -> dict:
    settings = get_settings()
    out = Path(output_dir or settings.model_path)
    out.mkdir(parents=True, exist_ok=True)

    X, y = prepare_features(df)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y
    )

    model = build_response_estimator()
    model.fit(X_train, y_train)
    preds = model.predict(X_test)
    proba = model.predict_proba(X_test)[:, 1]

    metrics = {
        "accuracy": round(float(accuracy_score(y_test, preds)), 4),
        "f1_score": round(float(f1_score(y_test, preds)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        "n_train": int(len(X_train)),
        "n_test": int(len(X_test)),
        "feature_columns": FEATURE_COLUMNS,
    }

    metrics["model_version"] = "v2"
    metrics["algorithm"] = "standardized_logistic_regression"
    model_path = out / settings.response_model
    joblib.dump({"model": model, "features": FEATURE_COLUMNS, "metrics": metrics}, model_path)

    from barekat_cell_therapy.ml.registry import register_model

    # The registry always lives next to the model file, so training into a scratch
    # directory (tests, validation runs) can never overwrite the production registry.
    register_model(
        version="v2",
        file=settings.response_model,
        metrics={k: v for k, v in metrics.items() if k != "feature_columns"},
        algorithm="standardized_logistic_regression",
        promote=True,
        model_dir=out,
    )
    # Invalidate cached predictor after retrain
    from barekat_cell_therapy.ml.predictor import load_response_model

    load_response_model.cache_clear()
    return metrics

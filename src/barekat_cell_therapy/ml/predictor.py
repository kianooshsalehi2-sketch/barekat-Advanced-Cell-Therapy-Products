"""Load and run inference of the response prediction model."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import math

import joblib
import pandas as pd

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS
from barekat_cell_therapy.ml.trainer import FEATURE_COLUMNS, add_derived_features
from barekat_cell_therapy.ml.governance import model_governance
from barekat_cell_therapy.ml.registry import load_registry


def _validated_numeric_map(values: dict, *, field: str) -> dict[str, float]:
    if not isinstance(values, dict):
        raise ValueError(f"{field} must be a mapping of feature names to finite numeric values")
    normalized: dict[str, float] = {}
    for key, raw in values.items():
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{field} values must be finite numeric values") from exc
        if not math.isfinite(value):
            raise ValueError(f"{field} values must be finite numeric values")
        normalized[str(key)] = value
    return normalized


def features_from_patient(
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    car_version: str,
) -> dict[str, float]:
    """Build validated, training-aligned features; omitted optional fields are zero-filled."""
    antigen_values = _validated_numeric_map(antigen_expression, field="antigen_expression")
    hla_values = _validated_numeric_map(hla_profile, field="hla_profile")

    for antigen, value in antigen_values.items():
        if antigen not in TUMOR_ANTIGENS:
            raise ValueError(f"Unknown tumor antigen: {antigen}")
        if not 0.0 <= value <= 100.0:
            raise ValueError(f"Antigen expression range must be between 0 and 100: {antigen}")
    for allele, value in hla_values.items():
        if allele not in {"HLA-A*02:01", "HLA-DRB1*01:01"}:
            raise ValueError(f"Unsupported HLA feature: {allele}")
        if value not in {0.0, 1.0, 2.0}:
            raise ValueError(f"HLA dosage must be one of 0, 1, or 2: {allele}")
    if car_version not in CAR_EFFICIENCY:
        raise ValueError(f"Unknown CAR version; expected a known CAR: {car_version}")

    features: dict[str, float] = {}
    for ag in TUMOR_ANTIGENS:
        features[f"{ag}_Expression"] = antigen_values.get(ag, 0.0)
    features["car_efficacy"] = float(CAR_EFFICIENCY[car_version])
    features["HLA_A0201"] = hla_values.get("HLA-A*02:01", 0.0)
    features["HLA_DRB10101"] = hla_values.get("HLA-DRB1*01:01", 0.0)
    derived = add_derived_features(pd.DataFrame([features])).iloc[0]
    features["max_expression"] = float(derived["max_expression"])
    features["efficacy_x_max_expr"] = float(derived["efficacy_x_max_expr"])
    return features


@lru_cache
def load_response_model(model_file: str | None = None) -> dict | None:
    settings = get_settings()
    path = Path(settings.model_path) / (model_file or settings.response_model)
    if not path.exists():
        return None
    return joblib.load(path)


def predict_response(
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    car_version: str,
) -> dict | None:
    """Predict response; None if the model is unavailable (fallback to heuristic)."""
    # Validate inputs even when the model artifact is missing, so invalid requests fail closed.
    features = features_from_patient(antigen_expression, hla_profile, car_version)
    bundle = load_response_model()
    if bundle is None:
        return None

    metrics = bundle.get("metrics", {})
    version = metrics.get("model_version", "v2")
    governance = model_governance(load_registry(), version=version)
    if get_settings().app_env == "production" and not governance["clinical_use_allowed"]:
        raise RuntimeError(f"Model {version} is not approved for production or clinical decision support")
    model = bundle["model"]
    feature_columns: list[str] = bundle.get("features", FEATURE_COLUMNS)
    X = pd.DataFrame([[features.get(c, 0.0) for c in feature_columns]], columns=feature_columns)
    proba = float(model.predict_proba(X)[0][1])
    pred = int(model.predict(X)[0])
    return {
        "response_probability": proba,
        "predicted_response": bool(pred == 1),
        "features": features,
        "feature_columns": feature_columns,
        "model": model,
        "model_version": version,
        "metrics": metrics,
        "governance": governance,
        "clinical_use_allowed": governance["clinical_use_allowed"],
        "treatment_decision_support_allowed": governance["treatment_decision_support_allowed"],
        "research_only": governance["research_only"],
        "validation_status": governance["clinical_validation_status"],
    }

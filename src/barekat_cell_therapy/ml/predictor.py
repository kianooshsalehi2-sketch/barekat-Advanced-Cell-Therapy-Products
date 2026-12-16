"""Load response models only through the evidence-aware model registry."""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS
from barekat_cell_therapy.ml.registry import (
    PRODUCTION_MODEL_RELEASE_ENABLED,
    load_registry,
)
from barekat_cell_therapy.ml.trainer import FEATURE_COLUMNS, add_derived_features


def features_from_patient(
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    car_version: str,
) -> dict[str, float]:
    """Build a feature dictionary aligned with the legacy model's training schema."""
    features: dict[str, float] = {}
    for ag in TUMOR_ANTIGENS:
        features[f"{ag}_Expression"] = float(antigen_expression.get(ag, 0.0))
    features["car_efficacy"] = float(CAR_EFFICIENCY.get(car_version, 0.7))
    features["HLA_A0201"] = float(hla_profile.get("HLA-A*02:01", 0))
    features["HLA_DRB10101"] = float(hla_profile.get("HLA-DRB1*01:01", 0))
    derived = add_derived_features(pd.DataFrame([features])).iloc[0]
    features["max_expression"] = float(derived["max_expression"])
    features["efficacy_x_max_expr"] = float(derived["efficacy_x_max_expr"])
    return features


def _registered_candidate(registry: dict, pipeline_mode: str) -> dict | None:
    # Defense in depth: even a hand-edited registry cannot activate production
    # models while the independently recomputable evidence pipeline is absent.
    if pipeline_mode == "production" and not PRODUCTION_MODEL_RELEASE_ENABLED:
        return None

    versions = registry.get("versions", [])
    production_version = registry.get("production_version")

    if production_version:
        entry = next(
            (
                item
                for item in versions
                if item.get("version") == production_version
                and item.get("status") == "production"
            ),
            None,
        )
        if (
            entry is None
            or entry.get("independent_validation_passed") is not True
            or not entry.get("independent_validation_report_file")
            or not entry.get("independent_validation_report_sha256")
        ):
            return None
        return entry

    # Development/simulated mode may load the latest candidate for engineering
    # tests and demonstrations. Production mode never falls back to candidates.
    if pipeline_mode == "production":
        return None
    candidates = [item for item in versions if item.get("status") == "candidate"]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item.get("created_at", ""))


@lru_cache
def load_response_model(model_file: str | None = None) -> dict | None:
    """Load an approved production model, or a candidate only in simulated mode.

    A file on disk is not sufficient for activation. The model must be present in
    the registry; production mode additionally requires an independent validation
    flag and a hashed validation report.
    """
    settings = get_settings()
    try:
        registry = load_registry(settings.model_path)
    except (OSError, ValueError):
        return None

    entry = _registered_candidate(registry, settings.pipeline_mode)
    if entry is None:
        return None

    registered_file = entry.get("file")
    if not registered_file or (model_file and model_file != registered_file):
        return None

    path = Path(settings.model_path) / registered_file
    if not path.is_file():
        return None
    recorded_model_hash = entry.get("model_file_sha256")
    if settings.pipeline_mode == "production" and (
        not recorded_model_hash
        or not entry.get("independent_validation_report_file")
        or not entry.get("independent_validation_report_sha256")
    ):
        return None
    if recorded_model_hash:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != recorded_model_hash:
            return None

    if settings.pipeline_mode == "production":
        report_path = Path(settings.model_path) / entry["independent_validation_report_file"]
        if not report_path.is_file():
            return None
        digest = hashlib.sha256()
        with report_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != entry["independent_validation_report_sha256"]:
            return None
    try:
        bundle = joblib.load(path)
    except (OSError, ValueError, EOFError):
        return None

    return bundle


def predict_response(
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    car_version: str,
) -> dict | None:
    """Predict response; return None if no registry-approved bundle is available."""
    bundle = load_response_model()
    if bundle is None:
        return None

    model = bundle["model"]
    feature_columns: list[str] = bundle.get("features", FEATURE_COLUMNS)
    features = features_from_patient(antigen_expression, hla_profile, car_version)
    X = pd.DataFrame([[features.get(c, 0.0) for c in feature_columns]], columns=feature_columns)
    proba = float(model.predict_proba(X)[0][1])
    pred = int(model.predict(X)[0])
    metrics = bundle.get("metrics", {})
    return {
        "response_probability": proba,
        "predicted_response": bool(pred == 1),
        "features": features,
        "feature_columns": feature_columns,
        "model": model,
        "model_version": metrics.get("model_version", "v1"),
        "metrics": metrics,
        "evidence_status": metrics.get("evidence_status", "not_independently_validated"),
        "training_data_provenance": bundle.get(
            "training_data_provenance",
            metrics.get("training_data_provenance", {"source_classification": "unverified"}),
        ),
        "independent_validation_passed": bundle.get(
            "independent_validation_passed", metrics.get("independent_validation_passed", False)
        ),
    }

"""Load and run inference of the response prediction model."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import io
import hashlib
import hmac
import math
import re

import joblib
import pandas as pd

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS
from barekat_cell_therapy.ml.trainer import FEATURE_COLUMNS, add_derived_features
from barekat_cell_therapy.ml.governance import model_governance
from barekat_cell_therapy.ml.registry import load_registry


class IncompleteV2FeatureSetError(ValueError):
    """Raised when a patient record cannot satisfy the legacy v2 input contract."""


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
    """Build the exact legacy v2 vector; missing measurements are never zero-filled."""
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
        raise ValueError(f"Unknown CAR version; expected a known legacy simulator class: {car_version}")

    missing_antigens = sorted(set(TUMOR_ANTIGENS).difference(antigen_values))
    required_hla = {"HLA-A*02:01", "HLA-DRB1*01:01"}
    missing_hla = sorted(required_hla.difference(hla_values))
    if missing_antigens or missing_hla:
        raise IncompleteV2FeatureSetError(
            "CellForge v2 inference blocked: missing measured feature(s); "
            f"antigens={missing_antigens}, HLA genotype/dosage={missing_hla}. "
            "Missing values cannot be interpreted as measured zero."
        )

    features: dict[str, float] = {
        f"{ag}_Expression": antigen_values[ag] for ag in TUMOR_ANTIGENS
    }
    features["car_efficacy"] = float(CAR_EFFICIENCY[car_version])
    features["HLA_A0201"] = hla_values["HLA-A*02:01"]
    features["HLA_DRB10101"] = hla_values["HLA-DRB1*01:01"]
    derived = add_derived_features(pd.DataFrame([features])).iloc[0]
    features["max_expression"] = float(derived["max_expression"])
    features["efficacy_x_max_expr"] = float(derived["efficacy_x_max_expr"])
    return features


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@lru_cache
def load_response_model(model_file: str | None = None) -> dict | None:
    settings = get_settings()
    filename = model_file or settings.response_model
    if getattr(settings, "app_env", "development") in {"staging", "production"} and filename != settings.response_model:
        raise RuntimeError("Deployment may load only the configured model artifact")

    path = Path(settings.model_path) / filename
    if not path.is_file():
        return None

    if getattr(settings, "app_env", "development") in {"staging", "production"}:
        expected_version = Path(settings.response_model).stem.rsplit("_", 1)[-1]
        registry = load_registry()
        matches = [
            entry for entry in registry.get("versions", [])
            if entry.get("version") == expected_version
        ]
        if len(matches) != 1:
            raise RuntimeError("Model registry must contain exactly one configured model version")
        entry = matches[0]
        expected_digest = entry.get("artifact_sha256")
        if (
            entry.get("file") != settings.response_model
            or not isinstance(expected_digest, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_digest)
        ):
            raise RuntimeError("Model registry is missing a valid artifact integrity record")
        # Hash and deserialize the same in-memory bytes to close the file-swap race.
        artifact_bytes = path.read_bytes()
        actual_digest = hashlib.sha256(artifact_bytes).hexdigest()
        deployment_pin = getattr(settings, "model_artifact_sha256", "")
        if not isinstance(deployment_pin, str) or not re.fullmatch(
            r"[a-fA-F0-9]{64}", deployment_pin
        ):
            raise RuntimeError(
                "MODEL_ARTIFACT_SHA256 must be a protected 64-character SHA-256 deployment pin"
            )
        if not hmac.compare_digest(actual_digest.lower(), deployment_pin.lower()):
            raise RuntimeError("Model artifact SHA-256 does not match the protected deployment pin")
        if not hmac.compare_digest(actual_digest.lower(), expected_digest.lower()):
            raise RuntimeError("Model artifact SHA-256 does not match the trusted registry record")

    # Joblib/pickle deserialization can execute code; never load unverified production artifacts.
    if getattr(settings, "app_env", "development") in {"staging", "production"}:
        return joblib.load(io.BytesIO(artifact_bytes))
    return joblib.load(path)


def predict_response(
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    car_version: str,
) -> dict | None:
    """Run legacy research-only v2 inference after exact input-contract validation."""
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
    missing_model_features = sorted(set(feature_columns).difference(features))
    if missing_model_features:
        raise RuntimeError(
            "Stored model artifact expects unsupported feature(s): "
            + ", ".join(missing_model_features)
        )
    X = pd.DataFrame([[features[c] for c in feature_columns]], columns=feature_columns)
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

#!/usr/bin/env python3
"""Evaluate the locked historical v2 model on an authorized patient-level cohort.

This performs a quantitative external-cohort performance assessment only. It never
re-trains or re-fits the model and never grants clinical-use authorization. The
legacy feature-design flaw (maximum across unrelated antigens) remains a blocker.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    roc_auc_score,
)

from barekat_cell_therapy.ml.clinical_data_contract import (
    V2_ANTIGEN_COLUMNS,
    V2_HLA_COLUMNS,
    validate_legacy_v2_clinical_cohort,
)
from barekat_cell_therapy.ml.predictor import features_from_patient
from scripts.restore_legacy_v2_artifact import (
    DEFAULT_OUTPUT as RESTORED_MODEL_PATH,
    EXPECTED_SHA256,
    restore_artifact,
)

ANTIGEN_NAMES = tuple(name.removesuffix("_Expression") for name in V2_ANTIGEN_COLUMNS)
DEFAULT_EXTERNAL_CSV = Path("authorized-external-v2-cohort.csv")
DEFAULT_REPORT = Path("reports/legacy-v2-external-evaluation.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_feature_frame(frame: pd.DataFrame, feature_columns: list[str]) -> pd.DataFrame:
    rows = []
    for _, row in frame.iterrows():
        antigen_values = {
            antigen: float(row[f"{antigen}_Expression"]) for antigen in ANTIGEN_NAMES
        }
        hla_values = {
            "HLA-A*02:01": int(row["HLA_A0201"]),
            "HLA-DRB1*01:01": int(row["HLA_DRB10101"]),
        }
        features = features_from_patient(
            antigen_values, hla_values, str(row["CAR_Model_Class"])
        )
        rows.append(features)
    X = pd.DataFrame(rows)
    missing = sorted(set(feature_columns).difference(X.columns))
    if missing:
        raise ValueError(f"Historical v2 model expects unavailable feature columns: {missing}")
    return X[feature_columns]


def bootstrap_auc_interval(
    y_true: np.ndarray,
    y_probability: np.ndarray,
    *,
    n_bootstrap: int = 2000,
    seed: int = 20261217,
) -> dict:
    rng = np.random.default_rng(seed)
    values = []
    n = len(y_true)
    for _ in range(n_bootstrap):
        indices = rng.integers(0, n, size=n)
        sample_y = y_true[indices]
        if np.unique(sample_y).size < 2:
            continue
        values.append(float(roc_auc_score(sample_y, y_probability[indices])))
    if len(values) < max(100, n_bootstrap // 2):
        return {
            "lower_95": None,
            "upper_95": None,
            "valid_replicates": len(values),
            "requested_replicates": n_bootstrap,
            "status": "insufficient_valid_bootstrap_replicates",
        }
    lower, upper = np.quantile(values, [0.025, 0.975])
    return {
        "lower_95": float(lower),
        "upper_95": float(upper),
        "valid_replicates": len(values),
        "requested_replicates": n_bootstrap,
        "status": "calculated",
    }


def calculate_metrics(
    y_true: np.ndarray,
    y_probability: np.ndarray,
    *,
    threshold: float = 0.5,
    n_bootstrap: int = 2000,
) -> dict:
    y_true = np.asarray(y_true, dtype=int)
    y_probability = np.asarray(y_probability, dtype=float)
    if len(y_true) != len(y_probability) or len(y_true) == 0:
        raise ValueError("Outcome and prediction arrays must be non-empty and have equal length")
    if set(np.unique(y_true)) != {0, 1}:
        raise ValueError("External cohort must contain both response classes")
    if not np.isfinite(y_probability).all() or ((y_probability < 0) | (y_probability > 1)).any():
        raise ValueError("Model produced invalid response probabilities")

    prediction = (y_probability >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, prediction, labels=[0, 1]).ravel()
    prevalence = float(y_true.mean())
    brier = float(brier_score_loss(y_true, y_probability))

    eps = np.finfo(float).eps
    clipped = np.clip(y_probability, eps, 1 - eps)
    logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
    calibration_model = LogisticRegression(C=1e6, solver="lbfgs", max_iter=2000)
    calibration_model.fit(logits, y_true)

    return {
        "n": int(len(y_true)),
        "responders": int(y_true.sum()),
        "non_responders": int((y_true == 0).sum()),
        "prevalence": prevalence,
        "threshold_prespecified": threshold,
        "roc_auc": float(roc_auc_score(y_true, y_probability)),
        "roc_auc_bootstrap_95_ci": bootstrap_auc_interval(
            y_true, y_probability, n_bootstrap=n_bootstrap
        ),
        "pr_auc_average_precision": float(average_precision_score(y_true, y_probability)),
        "accuracy_at_threshold": float(accuracy_score(y_true, prediction)),
        "sensitivity_at_threshold": float(tp / (tp + fn)) if tp + fn else None,
        "specificity_at_threshold": float(tn / (tn + fp)) if tn + fp else None,
        "confusion_matrix": {
            "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)
        },
        "brier_score": brier,
        "prevalence_only_brier_baseline": float(prevalence * (1 - prevalence)),
        "brier_minus_prevalence_baseline": float(brier - prevalence * (1 - prevalence)),
        "calibration_intercept": float(calibration_model.intercept_[0]),
        "calibration_slope": float(calibration_model.coef_[0][0]),
        "calibration_note": (
            "Descriptive calibration fit on the external cohort; no recalibration was "
            "applied to the locked model predictions."
        ),
    }


def evaluate_locked_v2(
    external_csv: Path,
    *,
    model_path: Path = RESTORED_MODEL_PATH,
    data_permission_reference: str | None = None,
    identity_attestation_reference: str | None = None,
    identity_attestation_issuer: str | None = None,
    n_bootstrap: int = 2000,
) -> dict:
    if not external_csv.is_file():
        raise FileNotFoundError(f"Authorized external cohort CSV not found: {external_csv}")

    model_sha = sha256_file(model_path)
    if model_sha != EXPECTED_SHA256:
        raise ValueError(
            "Refusing evaluation with a non-canonical or modified model artifact: "
            f"{model_sha}"
        )

    frame = pd.read_csv(external_csv, dtype={"Patient_ID": "string"})
    schema = validate_legacy_v2_clinical_cohort(
        frame, cohort_role="locked_external_evaluation"
    )
    bundle = joblib.load(model_path)
    model = bundle["model"]
    feature_columns = list(bundle.get("features", []))
    if not feature_columns:
        raise ValueError("Canonical v2 model artifact does not declare feature order")

    X = build_feature_frame(frame, feature_columns)
    y = pd.to_numeric(frame["Treatment_Response"], errors="raise").to_numpy(dtype=int)
    probability = model.predict_proba(X)[:, 1]
    metrics = calculate_metrics(y, probability, n_bootstrap=n_bootstrap)

    permission_supplied = bool(data_permission_reference and data_permission_reference.strip())
    attestation_supplied = bool(
        identity_attestation_reference and identity_attestation_reference.strip()
        and identity_attestation_issuer and identity_attestation_issuer.strip()
    )
    return {
        "evaluation_type": "locked_model_external_cohort_performance_assessment",
        "model_version": "v2",
        "model_sha256": model_sha,
        "dataset_sha256": sha256_file(external_csv),
        "dataset_path": str(external_csv),
        "cohort_schema_audit": schema,
        "metrics": metrics,
        "data_use_permission_reference_supplied": permission_supplied,
        "identity_attestation_reference_supplied": attestation_supplied,
        "identity_attestation_cryptographically_verified": False,
        "external_cohort_independence_verified": False,
        "clinical_validation_established": False,
        "clinical_use_allowed": False,
        "treatment_decision_support_allowed": False,
        "research_only": True,
        "blocking_limitations": [
            "The historical v2 artifact was trained on synthetic simulator data.",
            "Legacy v2 maximum-antigen aggregation is not conditioned on the CAR construct's cognate target.",
            "This script does not authenticate data-use permissions or identity attestations.",
            "Independent clinical/statistical review and biological feature-semantic validation remain required.",
        ],
        "status": (
            "external_performance_metrics_calculated_but_independence_and_clinical_validity_not_established"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-csv", type=Path, default=DEFAULT_EXTERNAL_CSV)
    parser.add_argument("--model", type=Path, default=RESTORED_MODEL_PATH)
    parser.add_argument("--data-permission-reference")
    parser.add_argument("--identity-attestation-reference")
    parser.add_argument("--identity-attestation-issuer")
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()

    if not args.model.is_file():
        restore_artifact(
            Path("data/models/archive/response_predictor_v2.pkl.b64"),
            args.model,
        )
    report = evaluate_locked_v2(
        args.external_csv,
        model_path=args.model,
        data_permission_reference=args.data_permission_reference,
        identity_attestation_reference=args.identity_attestation_reference,
        identity_attestation_issuer=args.identity_attestation_issuer,
        n_bootstrap=args.bootstrap,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

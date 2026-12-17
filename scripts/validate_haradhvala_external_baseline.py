#!/usr/bin/env python3
"""Evaluate a locked, shared-feature PBMC response baseline on Haradhvala.

This is an exploratory cross-study transfer analysis, not a clinical model and
not a validation of the plasma cfRNA track. Only exact shared cell-frequency
columns are used. The optional pDC/pDCs alias is deliberately excluded until
its feature definition is source-verified.

Haradhvala response semantics are R=Responder and NR=Non-responder, based on
the original study's six-month clinical response definition. This differs
from GSE290722, where R means Relapsed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    roc_auc_score,
)

from train_real_response_baseline import build_model, load_gse267097

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRAIN = ROOT / "data/real/GSE267097/250126_Features_for_model.csv"
DEFAULT_VALIDATION = ROOT / "data/real/Haradhvala/haradvala_cell_type_abundance_by_response.csv"
DEFAULT_OUTPUT = ROOT / "data/real/Haradhvala/derived/haradhvala_pbmc_transfer_report.json"
LABEL_MAP = {"NR": 0, "R": 1}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def exact_shared_features(
    training_columns: list[str], validation_columns: list[str]
) -> list[str]:
    """Return exact-name shared features in training-column order."""
    validation = set(validation_columns)
    return [name for name in training_columns if name in validation]


def load_haradhvala(path: Path) -> tuple[pd.DataFrame, pd.Series, dict[str, Any]]:
    """Load the 20-row baseline PBMC export with explicit response semantics."""
    if not path.is_file():
        raise FileNotFoundError(f"Haradhvala feature file not found: {path}")

    frame = pd.read_csv(path)
    required = {"sample_id", "Product", "response"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Haradhvala file is missing required columns: {sorted(missing)}")
    if frame["sample_id"].isna().any() or frame["sample_id"].duplicated().any():
        raise ValueError("Haradhvala sample_id must be present and unique.")
    if not frame["sample_id"].astype(str).str.fullmatch(r"Patient[0-9]+-Baseline").all():
        raise ValueError("Haradhvala export must contain baseline patient samples only.")

    labels_raw = frame["response"].astype(str).str.strip()
    unknown = sorted(set(labels_raw).difference(LABEL_MAP))
    if unknown:
        raise ValueError(f"Unexpected Haradhvala response labels: {unknown}")
    labels = labels_raw.map(LABEL_MAP).astype("int8")

    feature_columns = [
        column for column in frame.columns
        if column not in {"sample_id", "Product", "response"}
    ]
    if not feature_columns:
        raise ValueError("No Haradhvala biological features remain.")
    features = frame[feature_columns].apply(pd.to_numeric, errors="coerce")
    if features.isna().any().any():
        raise ValueError("Haradhvala features contain missing or non-numeric values.")
    values = features.to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Haradhvala features contain non-finite values.")
    if ((values < 0) | (values > 1)).any():
        raise ValueError("Haradhvala cell-frequency features must lie within [0, 1].")
    if labels.nunique() != 2 or labels.value_counts().min() < 2:
        raise ValueError("Haradhvala requires at least two records in each response class.")

    product_codes = frame["Product"].astype(str).value_counts().sort_index().to_dict()
    metadata = {
        "source_file": str(path),
        "source_file_bytes": int(path.stat().st_size),
        "source_file_sha256": sha256_file(path),
        "patient_count": int(len(frame)),
        "unique_sample_count": int(frame["sample_id"].nunique()),
        "feature_count": int(len(feature_columns)),
        "response_counts": {
            "R_responder": int((labels == 1).sum()),
            "NR_non_responder": int((labels == 0).sum()),
        },
        "product_code_counts_unmapped": {
            str(key): int(value) for key, value in product_codes.items()
        },
        "product_code_mapping": "UNRESOLVED; Product is not used as a model feature",
        "response_semantics": {
            "R": "Responder",
            "NR": "Non-responder",
            "definition": (
                "Responders had no radiographic relapse by six months; "
                "non-responders had no initial response at day 28 or progressed "
                "before the six-month follow-up window."
            ),
            "source": "Haradhvala et al., Nature Medicine (2022), Methods"
        },
        "features": feature_columns,
    }
    return features, labels, metadata


def bootstrap_auc_interval(
    labels: np.ndarray, probabilities: np.ndarray, iterations: int, seed: int
) -> tuple[list[float] | None, int]:
    """Patient-level bootstrap interval for the external-study AUC."""
    rng = np.random.default_rng(seed)
    scores: list[float] = []
    n = len(labels)
    for _ in range(iterations):
        indexes = rng.integers(0, n, size=n)
        sampled = labels[indexes]
        if np.unique(sampled).size < 2:
            continue
        scores.append(float(roc_auc_score(sampled, probabilities[indexes])))
    if len(scores) < max(20, iterations // 10):
        return None, len(scores)
    low, high = np.quantile(np.asarray(scores), [0.025, 0.975])
    return [round(float(low), 4), round(float(high), 4)], len(scores)


def run_analysis(
    training_path: Path = DEFAULT_TRAIN,
    validation_path: Path = DEFAULT_VALIDATION,
    output_path: Path = DEFAULT_OUTPUT,
    bootstrap_iterations: int = 5000,
    seed: int = 20261217,
) -> dict[str, Any]:
    """Fit on GSE267097 only and score the locked Haradhvala baseline cohort."""
    if bootstrap_iterations < 100:
        raise ValueError("Use at least 100 bootstrap iterations for a report.")

    train_frame, train_labels, train_metadata = load_gse267097(training_path)
    validation_frame, validation_labels, validation_metadata = load_haradhvala(
        validation_path
    )
    shared = exact_shared_features(
        list(train_frame.columns), list(validation_frame.columns)
    )
    if len(shared) != 14:
        raise ValueError(
            "Expected 14 exact-name shared cell-frequency features; "
            f"observed {len(shared)}: {shared}"
        )

    # No feature selection, normalization, imputation or threshold tuning is
    # performed on the Haradhvala validation cohort.
    model = build_model()
    model.fit(train_frame[shared], train_labels)
    probabilities = model.predict_proba(validation_frame[shared])[:, 1]
    predictions = (probabilities >= 0.5).astype("int8")
    truth = validation_labels.to_numpy(dtype="int8")
    tn, fp, fn, tp = confusion_matrix(truth, predictions, labels=[0, 1]).ravel()
    auc_ci, valid_bootstrap = bootstrap_auc_interval(
        truth, probabilities, bootstrap_iterations, seed
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "analysis_id": "HARADHVALA_GSE197268_PBMC_EXACT_FEATURE_TRANSFER",
        "analysis_status": "COMPLETED_RESEARCH_ONLY",
        "clinical_use": False,
        "model_promotion": "BLOCKED",
        "interpretation": (
            "Exploratory cross-study PBMC feature-transfer evaluation. "
            "This is not plasma cfRNA validation, not clinical validation, "
            "and not sufficient by itself to pass the TRL-5 response gate."
        ),
        "training": {
            "accession": "GSE267097",
            "patient_count": int(len(train_labels)),
            "response_counts": {
                "R_responder": int((train_labels == 1).sum()),
                "NR_non_responder": int((train_labels == 0).sum()),
            },
            "endpoint": "response_1m_or_3m",
            "evaluation_role": "training_cohort_only",
            "source_file_sha256": train_metadata["source_file_sha256"],
        },
        "validation": {
            "accession": "GSE197268",
            "study": "Haradhvala et al., Nature Medicine 2022",
            "patient_count": int(len(validation_labels)),
            "response_counts": validation_metadata["response_counts"],
            "endpoint": "six_month radiographic relapse / initial response definition",
            "evaluation_role": "independent_study_holdout",
            "source_file_sha256": validation_metadata["source_file_sha256"],
            "identity_overlap": (
                "NOT_VERIFIED: the public pseudonymous identifiers are from "
                "different namespaces; no direct cross-study patient crosswalk "
                "is available in the staged files."
            ),
            "product_code_counts_unmapped": validation_metadata[
                "product_code_counts_unmapped"
            ],
            "product_code_mapping": "UNRESOLVED; no product-stratified claims",
        },
        "feature_contract": {
            "feature_count": len(shared),
            "exact_shared_features": shared,
            "pDC_alias_candidate_excluded": {
                "training_name": "pDCs",
                "validation_name": "pDC",
                "reason": "Not included until feature definition equivalence is source-verified."
            },
            "unmatched_validation_features": [
                name for name in validation_frame.columns if name not in train_frame.columns
            ],
            "unmatched_training_features": [
                name for name in train_frame.columns if name not in validation_frame.columns
            ],
            "harmonization": (
                "Exact-name overlap of numeric baseline PBMC cell-frequency features; "
                "assay processing and feature-unit equivalence still require expert review."
            ),
        },
        "model": {
            "estimator": "GSE267097 fixed LogisticRegression pipeline",
            "preprocessing": "Training-fitted median imputation and StandardScaler",
            "class_weight": "balanced",
            "threshold": 0.5,
            "feature_selection_on_validation": False,
            "threshold_tuning_on_validation": False,
        },
        "metrics": {
            "roc_auc": round(float(roc_auc_score(truth, probabilities)), 4),
            "roc_auc_patient_bootstrap_95_ci": auc_ci,
            "bootstrap_iterations": bootstrap_iterations,
            "valid_bootstrap_iterations": valid_bootstrap,
            "average_precision": round(float(average_precision_score(truth, probabilities)), 4),
            "accuracy": round(float(accuracy_score(truth, predictions)), 4),
            "balanced_accuracy": round(float(balanced_accuracy_score(truth, predictions)), 4),
            "sensitivity": round(float(tp / (tp + fn)), 4) if (tp + fn) else None,
            "specificity": round(float(tn / (tn + fp)), 4) if (tn + fp) else None,
            "brier_score": round(float(brier_score_loss(truth, probabilities)), 4),
            "confusion_matrix": {
                "true_negative": int(tn),
                "false_positive": int(fp),
                "false_negative": int(fn),
                "true_positive": int(tp),
            },
        },
        "limitations": [
            "The 20-row Haradhvala file is the available baseline feature subset, not all 32 study participants or all 109 GEO samples.",
            "The Haradhvala six-month endpoint differs from GSE267097 response_1m_or_3m; this is endpoint-near transportability evidence, not an exact endpoint replication.",
            "Patient identity overlap cannot be ruled out from pseudonymous IDs alone.",
            "Product codes 0/1 are not mapped to axi-cel/tisa-cel in this analysis; no product-stratified performance is claimed.",
            "Only 14 exact-name shared features are used; the pDC/pDCs candidate alias is excluded.",
            "The 20-patient validation set is small and uncertainty is substantial.",
            "The cohort is PBMC-derived and cannot validate the plasma cfRNA response model.",
            "This result does not qualify CRS, ICANS or ICAHT predictors."
        ],
        "provenance": {
            "training_source": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE267097",
            "validation_source": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE197268",
            "original_publication": "https://www.nature.com/articles/s41591-022-01959-0",
            "feature_export_source": "https://github.com/AmitLab/CAR_T",
            "original_study_repository": "https://github.com/getzlab/Haradhvala_et_al_2022",
            "analysis_code_sha256": sha256_file(Path(__file__)),
        },
    }
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    report["output_path"] = str(output_path)
    report["output_sha256"] = sha256_file(output_path)
    print(json.dumps(report, indent=2, sort_keys=True))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-data", type=Path, default=DEFAULT_TRAIN)
    parser.add_argument("--validation-data", type=Path, default=DEFAULT_VALIDATION)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--bootstrap-iterations", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261217)
    args = parser.parse_args()
    run_analysis(
        training_path=args.training_data,
        validation_path=args.validation_data,
        output_path=args.output,
        bootstrap_iterations=args.bootstrap_iterations,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()

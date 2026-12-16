#!/usr/bin/env python3
"""Train and evaluate a research-only response baseline on the staged GSE267097 cohort.

This script deliberately does not replace the synthetic demo model used by the
existing API. The real cohort has a different feature schema and must not be
silently mapped to CAR_Type/HLA/antigen-expression inputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    roc_auc_score,
)
from sklearn.model_selection import LeaveOneOut, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "real" / "GSE267097" / "250126_Features_for_model.csv"
DEFAULT_OUTPUT = ROOT / "data" / "real" / "GSE267097" / "derived"
EXCLUDED_PATIENT_IDS = {
    "Poc-6",
    "Poc-7",
    "Poc-8",
    "Poc-9",
    "Poc-10",
    "Poc-11",
}
LABEL_MAP = {"NR": 0, "R": 1}
B_CATEGORY_MAP = {"not_defined": 0.0, "malignant": -1.0, "healthy_like": 1.0}


def load_gse267097(path: Path = DEFAULT_DATA) -> tuple[pd.DataFrame, pd.Series, dict[str, Any]]:
    """Load the published feature export and apply the source notebook's exclusions."""
    if not path.is_file():
        raise FileNotFoundError(f"GSE267097 feature file not found: {path}")

    frame = pd.read_csv(path)
    required = {"Patient_ID", "response_1m_or_3m"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"GSE267097 file is missing required columns: {sorted(missing)}")
    if frame["Patient_ID"].isna().any():
        raise ValueError("Patient_ID contains missing values.")
    if frame["Patient_ID"].duplicated().any():
        duplicates = frame.loc[frame["Patient_ID"].duplicated(), "Patient_ID"].tolist()
        raise ValueError(f"Patient-level table contains duplicate IDs: {duplicates}")

    raw_labels = set(frame["response_1m_or_3m"].dropna().astype(str))
    unknown_labels = raw_labels.difference(LABEL_MAP)
    if unknown_labels:
        raise ValueError(f"Unexpected response labels: {sorted(unknown_labels)}")
    if frame["response_1m_or_3m"].isna().any():
        raise ValueError("response_1m_or_3m contains missing labels.")

    excluded_present = sorted(set(frame["Patient_ID"]).intersection(EXCLUDED_PATIENT_IDS))
    analysis = frame.loc[~frame["Patient_ID"].isin(EXCLUDED_PATIENT_IDS)].copy()
    if analysis.empty:
        raise ValueError("No patients remain after applying the published exclusions.")

    y = analysis["response_1m_or_3m"].map(LABEL_MAP).astype("int8")
    drop_columns = {
        "Patient_ID",
        "response_1m_or_3m",
        "Bcategory_number",
    }
    drop_columns.update(
        column
        for column in analysis.columns
        if not str(column).strip() or str(column).startswith("Unnamed:")
    )
    feature_frame = analysis.drop(columns=[c for c in drop_columns if c in analysis.columns])

    if "Bcategory" in feature_frame.columns:
        mapped = feature_frame["Bcategory"].map(B_CATEGORY_MAP)
        if mapped.isna().any():
            unknown = sorted(feature_frame.loc[mapped.isna(), "Bcategory"].astype(str).unique())
            raise ValueError(f"Unexpected Bcategory values: {unknown}")
        feature_frame["Bcategory"] = mapped

    for column in feature_frame.columns:
        feature_frame[column] = pd.to_numeric(feature_frame[column], errors="coerce")

    feature_frame = feature_frame.replace([np.inf, -np.inf], np.nan)
    all_missing = feature_frame.columns[feature_frame.isna().all()].tolist()
    if all_missing:
        raise ValueError(f"Features are entirely missing after conversion: {all_missing}")
    if feature_frame.shape[1] == 0:
        raise ValueError("No model features remain after removing identifiers and labels.")
    if y.nunique() != 2 or y.value_counts().min() < 5:
        raise ValueError("The research baseline requires at least five patients in both classes.")

    metadata = {
        "dataset": "GSE267097",
        "source_file": str(path),
        "source_file_bytes": int(path.stat().st_size),
        "source_file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "patient_ids": analysis["Patient_ID"].astype(str).tolist(),
        "raw_records": int(len(frame)),
        "raw_unique_patients": int(frame["Patient_ID"].nunique()),
        "excluded_patient_ids_present": excluded_present,
        "excluded_records": int(len(excluded_present)),
        "analysis_records": int(len(analysis)),
        "analysis_outcome_counts": {
            "R": int((y == 1).sum()),
            "NR": int((y == 0).sum()),
        },
        "feature_count": int(feature_frame.shape[1]),
        "features": list(feature_frame.columns),
        "label_map": LABEL_MAP,
        "endpoint": "response_1m_or_3m",
        "exclusion_source": (
            "AmitLab/CAR_T fig4/prediction_notebooks/CAR_T_experiment_rev.ipynb"
        ),
        "scope": "research_only_internal_validation",
    }
    return feature_frame.astype(float), y, metadata


def build_model() -> Pipeline:
    """Return a fixed, regularized baseline; no tuning is done on the evaluation folds."""
    return Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "classifier",
                LogisticRegression(
                    C=1.0,
                    class_weight="balanced",
                    max_iter=5000,
                    random_state=42,
                    solver="lbfgs",
                ),
            ),
        ]
    )


def bootstrap_auc_interval(
    y_true: np.ndarray,
    y_score: np.ndarray,
    iterations: int = 1000,
    seed: int = 42,
) -> list[float] | None:
    """Estimate a patient-resampled percentile interval for the internal AUC."""
    rng = np.random.default_rng(seed)
    scores: list[float] = []
    n = len(y_true)
    for _ in range(iterations):
        indexes = rng.integers(0, n, size=n)
        sampled_y = y_true[indexes]
        if np.unique(sampled_y).size < 2:
            continue
        scores.append(float(roc_auc_score(sampled_y, y_score[indexes])))
    if len(scores) < max(20, iterations // 10):
        return None
    lower, upper = np.quantile(np.asarray(scores), [0.025, 0.975])
    return [round(float(lower), 4), round(float(upper), 4)]


def evaluate_leave_one_patient_out(
    features: pd.DataFrame,
    labels: pd.Series,
    bootstrap_iterations: int = 1000,
) -> tuple[dict[str, Any], np.ndarray]:
    """Produce one out-of-fold prediction per patient using leave-one-patient-out CV."""
    model = build_model()
    probabilities = cross_val_predict(
        model,
        features,
        labels,
        cv=LeaveOneOut(),
        method="predict_proba",
    )[:, 1]
    predictions = (probabilities >= 0.5).astype("int8")
    truth = labels.to_numpy(dtype="int8")
    tn, fp, fn, tp = confusion_matrix(truth, predictions, labels=[0, 1]).ravel()

    report = {
        "evaluation": "leave_one_patient_out_internal_only",
        "patient_count": int(len(truth)),
        "positive_class": "R",
        "negative_class": "NR",
        "threshold": 0.5,
        "roc_auc": round(float(roc_auc_score(truth, probabilities)), 4),
        "roc_auc_bootstrap_95_ci": bootstrap_auc_interval(
            truth, probabilities, iterations=bootstrap_iterations
        ),
        "average_precision": round(float(average_precision_score(truth, probabilities)), 4),
        "accuracy": round(float(accuracy_score(truth, predictions)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(truth, predictions)), 4),
        "sensitivity": round(float(tp / (tp + fn)), 4) if (tp + fn) else None,
        "specificity": round(float(tn / (tn + fp)), 4) if (tn + fp) else None,
        "brier_score": round(float(brier_score_loss(truth, probabilities)), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "external_validation": "not_performed",
        "clinical_use": False,
        "interpretation": (
            "Exploratory internal baseline only. These estimates do not establish "
            "clinical validity or TRL 5; an independently harmonized cohort is required."
        ),
    }
    return report, probabilities


def run_research_baseline(
    data_path: Path,
    output_dir: Path,
    bootstrap_iterations: int = 1000,
    save_model: bool = False,
) -> dict[str, Any]:
    """Evaluate the research cohort and persist hash-linked audit artifacts."""
    features, labels, metadata = load_gse267097(data_path)
    report, probabilities = evaluate_leave_one_patient_out(
        features, labels, bootstrap_iterations=bootstrap_iterations
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    patient_ids = metadata["patient_ids"]
    cohort_metadata = {key: value for key, value in metadata.items() if key != "patient_ids"}

    prediction_frame = pd.DataFrame(
        {
            "Patient_ID": patient_ids,
            "observed_response": labels.map({1: "R", 0: "NR"}).to_numpy(),
            "predicted_response": np.where(probabilities >= report["threshold"], "R", "NR"),
            "probability_R": probabilities,
            "decision_threshold": report["threshold"],
        }
    )
    prediction_path = output_dir / "gse267097_lopo_predictions.csv"
    prediction_frame.to_csv(prediction_path, index=False, float_format="%.10g")
    prediction_metadata = {
        "file": prediction_path.name,
        "sha256": hashlib.sha256(prediction_path.read_bytes()).hexdigest(),
        "row_count": int(len(prediction_frame)),
        "patient_level": True,
    }

    result: dict[str, Any] = {
        "schema_version": 1,
        "cohort": cohort_metadata,
        "metrics": report,
        "prediction_artifact": prediction_metadata,
        "clinical_use": False,
        "model_scope": "research_only",
    }

    if save_model:
        bundle = {
            "model": build_model().fit(features, labels),
            "model_scope": "research_only",
            "clinical_use": False,
            "dataset": "GSE267097",
            "endpoint": "response_1m_or_3m",
            "label_map": LABEL_MAP,
            "feature_columns": list(features.columns),
            "cohort_metadata": cohort_metadata,
            "evaluation_metrics": report,
            "provenance": {
                "source_file_sha256": metadata["source_file_sha256"],
                "script_sha256": metadata["script_sha256"],
                "exclusion_source": metadata["exclusion_source"],
            },
        }
        model_path = output_dir / "gse267097_response_baseline.joblib"
        joblib.dump(bundle, model_path)
        result["model_artifact"] = {
            "file": model_path.name,
            "sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
            "scope": "research_only",
        }

    report_path = output_dir / "gse267097_research_baseline_report.json"
    result["runtime"] = {
        "python_version": __import__("platform").python_version(),
        "numpy_version": np.__version__,
        "pandas_version": pd.__version__,
        "scikit_learn_version": __import__("sklearn").__version__,
        "joblib_version": joblib.__version__,
    }
    report_path.write_text(
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    artifacts = {
        "source_data": data_path,
        "analysis_script": Path(__file__),
        "patient_level_oof_predictions": prediction_path,
        "research_baseline_report": report_path,
    }
    if save_model:
        artifacts["research_only_model"] = model_path

    manifest = {
        "schema_version": 1,
        "dataset": "GSE267097",
        "scope": "research_only_internal_validation",
        "clinical_use": False,
        "artifacts": {
            name: {
                "file": str(path.name),
                "bytes": int(path.stat().st_size),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for name, path in artifacts.items()
        },
    }
    manifest_path = output_dir / "gse267097_artifact_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    result["artifact_manifest"] = {
        "file": manifest_path.name,
        "sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--bootstrap-iterations", type=int, default=1000)
    parser.add_argument(
        "--save-model",
        action="store_true",
        help="Save a research-only model bundle; it is not used by the production API.",
    )
    args = parser.parse_args()
    if args.bootstrap_iterations < 100:
        parser.error("--bootstrap-iterations must be at least 100.")

    result = run_research_baseline(
        data_path=args.data,
        output_dir=args.output_dir,
        bootstrap_iterations=args.bootstrap_iterations,
        save_model=args.save_model,
    )
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()

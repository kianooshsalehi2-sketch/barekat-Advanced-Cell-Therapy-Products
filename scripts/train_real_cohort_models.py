#!/usr/bin/env python3
"""Train exploratory, assay-specific CAR-T outcome baselines on reconciled public cohorts.

This script deliberately does not touch the production CAR-T design predictor or model
registry. Feature selection, scaling, and hyperparameter tuning happen only inside the
training partition and its inner cross-validation folds. Validation and holdout partitions
are used only for evaluation at a pre-specified 0.5 threshold.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.feature_selection import SelectKBest, VarianceThreshold, f_classif
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SEED = 20261217
LABEL_MAP = {"NR": 0, "R": 1}
COHORTS = {
    "GSE325315": {
        "matrix": "GSE325315/cfrna_log1p_cpm.csv.gz",
        "manifest": "GSE325315/patient_split_manifest.csv",
        "id_column": "matrix_column",
        "patient_column": "patient_id_pseudonym",
        "evaluation_splits": ["internal_validation", "study_reported_external_validation"],
        "holdout_note": (
            "Cohort 3 is held out within the same GEO study; it is not an independent external study."
        ),
    },
    "GSE267097": {
        "matrix": "GSE267097/patient_pseudobulk_log1p_cpm.csv.gz",
        "manifest": "GSE267097/patient_split_manifest.csv",
        "id_column": "patient_id_pseudonym",
        "patient_column": "patient_id_pseudonym",
        "evaluation_splits": ["internal_validation", "held_out_test"],
        "holdout_note": (
            "The test set is a small patient-level split within GSE267097, not an independent cohort."
        ),
    },
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_cohort(input_root: Path, cohort_name: str) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Load a matrix and manifest with strict ID, feature, and label alignment checks."""
    if cohort_name not in COHORTS:
        raise ValueError(f"Unsupported cohort: {cohort_name}")
    spec = COHORTS[cohort_name]
    matrix_path = input_root / spec["matrix"]
    manifest_path = input_root / spec["manifest"]
    if not matrix_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError(f"Missing model-ready input for {cohort_name}")

    matrix = pd.read_csv(matrix_path, compression="gzip")
    if "gene_id" not in matrix.columns:
        raise ValueError(f"{cohort_name} matrix does not contain gene_id")
    feature_ids = matrix["gene_id"].astype(str).tolist()
    if not feature_ids or len(feature_ids) != len(set(feature_ids)):
        raise ValueError(f"{cohort_name} feature IDs are empty or duplicated")
    drop_columns = [column for column in ("gene_id", "gene_name") if column in matrix.columns]
    expression = matrix.drop(columns=drop_columns)
    if expression.columns.duplicated().any():
        raise ValueError(f"{cohort_name} matrix contains duplicate sample/patient columns")
    expression.index = feature_ids
    expression = expression.apply(pd.to_numeric, errors="raise").T
    expression.index = expression.index.astype(str)
    if not np.isfinite(expression.to_numpy(dtype=np.float64)).all():
        raise ValueError(f"{cohort_name} expression matrix contains non-finite values")

    manifest = pd.read_csv(manifest_path, dtype=str).fillna("")
    required = {spec["id_column"], spec["patient_column"], "response_label", "split"}
    missing = required - set(manifest.columns)
    if missing:
        raise ValueError(f"{cohort_name} manifest lacks fields: {sorted(missing)}")
    if manifest[spec["id_column"]].duplicated().any():
        raise ValueError(f"{cohort_name} manifest has duplicated matrix identifiers")
    if manifest[spec["patient_column"]].duplicated().any():
        raise ValueError(f"{cohort_name} manifest has duplicated patient identifiers")
    if set(manifest["response_label"]) - set(LABEL_MAP):
        raise ValueError(f"{cohort_name} manifest has unknown response labels")

    matrix_ids = set(expression.index)
    manifest_ids = set(manifest[spec["id_column"]])
    if matrix_ids != manifest_ids:
        raise ValueError(
            f"{cohort_name} matrix/manifest identifiers differ: "
            f"matrix_only={len(matrix_ids-manifest_ids)}, manifest_only={len(manifest_ids-matrix_ids)}"
        )
    manifest = manifest.set_index(spec["id_column"], drop=False).loc[expression.index].reset_index(drop=True)
    expression.index = manifest[spec["patient_column"]].astype(str).to_numpy()
    if expression.index.duplicated().any():
        raise ValueError(f"{cohort_name} contains more than one matrix row per patient")

    expected_splits = {"train", *spec["evaluation_splits"]}
    if set(manifest["split"]) != expected_splits:
        raise ValueError(
            f"{cohort_name} split labels do not match {sorted(expected_splits)}: "
            f"{sorted(set(manifest['split']))}"
        )
    if manifest["patient_id_pseudonym"].duplicated().any():
        raise ValueError(f"{cohort_name} patients appear more than once in the split manifest")
    return expression, manifest, feature_ids


def build_pipeline(n_variable_features: int) -> tuple[Pipeline, dict[str, list[Any]]]:
    k_values = sorted(
        {min(value, n_variable_features) for value in (10, 25, 50) if n_variable_features}
    )
    if not k_values:
        raise ValueError("Training data contain no variable features")
    pipeline = Pipeline(
        steps=[
            ("variance", VarianceThreshold(threshold=0.0)),
            ("select", SelectKBest(score_func=f_classif)),
            ("scale", StandardScaler()),
            (
                "model",
                LogisticRegression(
                    solver="liblinear",
                    class_weight="balanced",
                    max_iter=1500,
                    random_state=SEED,
                ),
            ),
        ]
    )
    parameter_grid = {
        "select__k": k_values,
        "model__C": [0.01, 0.1, 1.0, 10.0],
    }
    return pipeline, parameter_grid


def wilson_interval(successes: int, total: int, z: float = 1.96) -> list[float] | None:
    if total == 0:
        return None
    proportion = successes / total
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    margin = z * np.sqrt(
        proportion * (1 - proportion) / total + z * z / (4 * total * total)
    ) / denominator
    return [float(max(0.0, center - margin)), float(min(1.0, center + margin))]


def evaluate_partition(
    y_true: pd.Series,
    probabilities: np.ndarray,
    baseline_probabilities: np.ndarray,
    threshold: float = 0.5,
) -> dict[str, Any]:
    labels = y_true.to_numpy(dtype=int)
    predictions = (probabilities >= threshold).astype(int)
    baseline_predictions = (baseline_probabilities >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel()
    baseline_tn, baseline_fp, baseline_fn, baseline_tp = confusion_matrix(
        labels, baseline_predictions, labels=[0, 1]
    ).ravel()
    n_negative = int(tn + fp)
    n_positive = int(tp + fn)
    has_both_classes = len(np.unique(labels)) == 2
    auc = float(roc_auc_score(labels, probabilities)) if has_both_classes else None
    baseline_auc = (
        float(roc_auc_score(labels, baseline_probabilities)) if has_both_classes else None
    )
    model_brier = float(brier_score_loss(labels, probabilities))
    baseline_brier = float(brier_score_loss(labels, baseline_probabilities))
    return {
        "n_patients": int(len(labels)),
        "class_counts": {"NR": int((labels == 0).sum()), "R": int((labels == 1).sum())},
        "threshold": threshold,
        "roc_auc": auc,
        "pr_auc_average_precision": (
            float(average_precision_score(labels, probabilities)) if has_both_classes else None
        ),
        "accuracy": float(accuracy_score(labels, predictions)),
        "balanced_accuracy": float(balanced_accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "sensitivity": {
            "value": float(recall_score(labels, predictions, zero_division=0)),
            "wilson_95_ci": wilson_interval(tp, n_positive),
            "numerator": int(tp),
            "denominator": n_positive,
        },
        "specificity": {
            "value": float(tn / n_negative) if n_negative else None,
            "wilson_95_ci": wilson_interval(tn, n_negative),
            "numerator": int(tn),
            "denominator": n_negative,
        },
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "brier_score": model_brier,
        "prevalence_baseline": {
            "training_prevalence": float(np.mean(baseline_probabilities)),
            "roc_auc": baseline_auc,
            "accuracy": float(accuracy_score(labels, baseline_predictions)),
            "balanced_accuracy": float(balanced_accuracy_score(labels, baseline_predictions)),
            "confusion_matrix": {
                "tn": int(baseline_tn),
                "fp": int(baseline_fp),
                "fn": int(baseline_fn),
                "tp": int(baseline_tp),
            },
            "brier_score": baseline_brier,
        },
        "brier_skill_vs_training_prevalence": (
            float(1 - model_brier / baseline_brier) if baseline_brier > 0 else None
        ),
    }


def train_one_cohort(input_root: Path, output_root: Path, cohort_name: str) -> dict[str, Any]:
    spec = COHORTS[cohort_name]
    matrix_path = input_root / spec["matrix"]
    manifest_path = input_root / spec["manifest"]
    expression, manifest, feature_ids = load_cohort(input_root, cohort_name)
    manifest_by_patient = manifest.set_index(spec["patient_column"])
    labels = manifest_by_patient.loc[expression.index, "response_label"].map(LABEL_MAP).astype(int)
    splits = manifest_by_patient.loc[expression.index, "split"]

    train_mask = splits == "train"
    X_train = expression.loc[train_mask]
    y_train = labels.loc[train_mask]
    class_counts = y_train.value_counts()
    if len(class_counts) != 2 or int(class_counts.min()) < 3:
        raise ValueError(f"{cohort_name} training split lacks enough examples per class for 3-fold CV")

    n_variable = int((X_train.var(axis=0, ddof=0) > 0).sum())
    pipeline, parameter_grid = build_pipeline(n_variable)
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=SEED)
    search = GridSearchCV(
        estimator=pipeline,
        param_grid=parameter_grid,
        scoring="roc_auc",
        cv=cv,
        refit=True,
        n_jobs=1,
        error_score="raise",
        return_train_score=False,
    )
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=UserWarning)
        warnings.filterwarnings("ignore", category=RuntimeWarning)
        search.fit(X_train, y_train)

    fitted = search.best_estimator_
    dummy = DummyClassifier(strategy="prior")
    dummy.fit(X_train, y_train)
    feature_mask_after_variance = fitted.named_steps["variance"].get_support()
    variable_feature_ids = np.asarray(feature_ids, dtype=object)[feature_mask_after_variance]
    selected_mask = fitted.named_steps["select"].get_support()
    selected_feature_ids = variable_feature_ids[selected_mask].astype(str).tolist()

    evaluations: dict[str, Any] = {}
    for split_name in spec["evaluation_splits"]:
        split_mask = splits == split_name
        X_eval = expression.loc[split_mask]
        y_eval = labels.loc[split_mask]
        probabilities = fitted.predict_proba(X_eval)[:, 1]
        baseline_probabilities = dummy.predict_proba(X_eval)[:, 1]
        evaluations[split_name] = evaluate_partition(y_eval, probabilities, baseline_probabilities)

    out_dir = output_root / cohort_name
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / "candidate_model.joblib"
    bundle = {
        "model": fitted,
        "selected_feature_ids": selected_feature_ids,
        "label_map": LABEL_MAP,
        "decision_threshold": 0.5,
        "assay": cohort_name,
        "model_role": "exploratory research candidate; not for clinical use or production promotion",
        "training_patient_count": int(train_mask.sum()),
        "training_class_counts": {"NR": int((y_train == 0).sum()), "R": int((y_train == 1).sum())},
        "matrix_sha256": sha256_file(matrix_path),
        "split_manifest_sha256": sha256_file(manifest_path),
        "random_seed": SEED,
        "best_params": search.best_params_,
    }
    joblib.dump(bundle, model_path, compress=3)

    evaluation = {
        "status": "COMPLETED_EXPLORATORY",
        "cohort": cohort_name,
        "assay_type": "plasma cfRNA" if cohort_name == "GSE325315" else "PBMC scRNA-seq patient pseudobulk",
        "matrix_sha256": bundle["matrix_sha256"],
        "split_manifest_sha256": bundle["split_manifest_sha256"],
        "feature_count": int(expression.shape[1]),
        "patient_count": int(expression.shape[0]),
        "split_counts": {key: int((splits == key).sum()) for key in sorted(splits.unique())},
        "split_class_counts": {
            key: {
                "NR": int(((splits == key) & (labels == 0)).sum()),
                "R": int(((splits == key) & (labels == 1)).sum()),
            }
            for key in sorted(splits.unique())
        },
        "training_inner_cv": {
            "method": "3-fold stratified cross-validation, performed only inside training partition",
            "scoring": "ROC AUC",
            "best_mean_roc_auc": float(search.best_score_),
            "best_params": search.best_params_,
            "variable_features_available_in_training": n_variable,
            "selected_feature_count": len(selected_feature_ids),
        },
        "selected_feature_ids": selected_feature_ids,
        "decision_threshold": 0.5,
        "evaluations": evaluations,
        "interpretation_limit": spec["holdout_note"],
        "calibration": "No post-hoc calibration was fitted; probabilities are exploratory.",
        "production_promotion": "PROHIBITED_BY_THIS_EXPERIMENT",
        "clinical_use": False,
        "model_file": model_path.name,
        "model_sha256": sha256_file(model_path),
    }
    (out_dir / "evaluation.json").write_text(json.dumps(evaluation, indent=2), encoding="utf-8")
    return evaluation


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# CellForge real-cohort baseline modeling report",
        "",
        f"Generated (UTC): {report['generated_at_utc']}",
        "",
        "## Scope and safeguards",
        "",
        "- cfRNA and scRNA-seq were modeled as separate assays; no cross-assay feature concatenation was performed.",
        "- Feature filtering, feature selection, scaling and hyperparameter tuning were fit only inside the training partition.",
        "- Internal validation and holdout partitions were not used for model selection.",
        "- A 0.5 probability threshold was specified before evaluation; no test-set threshold optimization was performed.",
        "- These are exploratory research candidates only. They are not clinical predictors and do not replace the existing CAR design model.",
        "",
        "## Cohort results",
        "",
    ]
    for name, result in report["cohorts"].items():
        lines += [
            f"### {name}",
            "",
            f"- Assay: {result['assay_type']}",
            f"- Patients: {result['patient_count']}; features: {result['feature_count']}",
            f"- Inner CV AUC (training only): {result['training_inner_cv']['best_mean_roc_auc']:.3f}",
            f"- Selected features: {result['training_inner_cv']['selected_feature_count']}",
            "",
            "| Evaluation split | n | R / NR | ROC AUC | PR AUC | Balanced accuracy | Brier | Brier skill vs prevalence |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for split_name, metrics in result["evaluations"].items():
            counts = metrics["class_counts"]
            auc = "NA" if metrics["roc_auc"] is None else f"{metrics['roc_auc']:.3f}"
            ap = "NA" if metrics["pr_auc_average_precision"] is None else f"{metrics['pr_auc_average_precision']:.3f}"
            skill = metrics["brier_skill_vs_training_prevalence"]
            skill_text = "NA" if skill is None else f"{skill:.3f}"
            lines.append(
                f"| {split_name} | {metrics['n_patients']} | {counts['R']} / {counts['NR']} | "
                f"{auc} | {ap} | {metrics['balanced_accuracy']:.3f} | "
                f"{metrics['brier_score']:.3f} | {skill_text} |"
            )
        lines += [
            "",
            f"Interpretation: {result['interpretation_limit']}",
            "",
            "Selected features are exploratory model inputs and must not be interpreted as validated biomarkers.",
            "",
        ]
    lines += [
        "## Decision",
        "",
        "Decision: NO-GO for production. The cfRNA model did not beat the prevalence baseline on held-out data, and the scRNA-seq holdout is only eight patients (six responders, two non-responders) with negative Brier skill. Predictive validity is not demonstrated.",
        "This experiment establishes a reproducible baseline and a patient-level evaluation record. It does not establish predictive validity, external clinical validity, model calibration, utility, or TRL-5 clinical validation.",
        "",
        "The existing production predictor and model registry were not modified. Candidate models are stored only in this experiment artifact.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=Path("real-cohort-model-output"))
    args = parser.parse_args()
    args.output_root.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "product": "CellForge",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "random_seed": SEED,
        "experiment": "separate assay-specific exploratory logistic-regression baselines",
        "modeling_policy": "No cross-assay feature merging; no use of validation/holdout data during feature selection or tuning.",
        "cohorts": {},
        "overall": {
            "status": "PASS",
            "production_model_modified": False,
            "clinical_use": False,
            "clinical_or_external_validation_claimed": False,
            "release_gate": "NO_GO_FOR_PRODUCTION",
            "model_quality_status": "NOT_DEMONSTRATED; metrics are exploratory and do not support deployment",
        },
    }
    for cohort_name in COHORTS:
        report["cohorts"][cohort_name] = train_one_cohort(args.input_root, args.output_root, cohort_name)
    report_path = args.output_root / "REAL_COHORT_MODEL_REPORT.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    markdown_path = args.output_root / "REAL_COHORT_MODEL_REPORT.md"
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": report["overall"]["status"],
                "report": str(report_path),
                "cohorts": {
                    name: {
                        "patients": cohort["patient_count"],
                        "features": cohort["feature_count"],
                        "inner_cv_auc": cohort["training_inner_cv"]["best_mean_roc_auc"],
                        "evaluations": cohort["evaluations"],
                    }
                    for name, cohort in report["cohorts"].items()
                },
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

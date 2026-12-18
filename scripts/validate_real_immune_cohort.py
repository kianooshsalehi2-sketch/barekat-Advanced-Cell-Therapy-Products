#!/usr/bin/env python3
"""Research-only external validation using the published immune-cell feature schema.

This is deliberately separate from CellForge v2, whose HLA/antigen features are
not present in these PBMC abundance cohorts. Source files are downloaded into a
temporary directory and are not written into the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SOURCE_ROOT = "https://raw.githubusercontent.com/AmitLab/CAR_T/main"
SOURCES = {
    "primary_features": f"{SOURCE_ROOT}/data/250126_Features_for_model.csv",
    "external_cell_frequency": (
        f"{SOURCE_ROOT}/data_old/"
        "haradvala_cell_type_abundance_by_response_complete_renamed.csv"
    ),
    "external_group_abundance": (
        f"{SOURCE_ROOT}/data_old/Harvdhala_cell_group_abundance_by_response.csv"
    ),
    "external_myeloid_pathways": (
        f"{SOURCE_ROOT}/data_old/Myeloid_Modulescore_all_pathways5genes.csv"
    ),
}
BAD_PRIMARY_IDS = {"Poc-6", "Poc-7", "Poc-8", "Poc-9", "Poc-10", "Poc-11"}
SOURCE_PATHS = {
    "primary_features": "data/real/GSE267097/processed/250126_Features_for_model.csv",
    "external_cell_frequency": (
        "data/real/GSE197268/derived/haradhvala_cell_type_abundance_by_response.csv"
    ),
    "external_group_abundance": (
        "data/real/GSE197268/derived/Haradhvala_cell_group_abundance_by_response.csv"
    ),
    "external_myeloid_pathways": (
        "data/real/GSE197268/derived/Myeloid_Modulescore_all_pathways5genes.csv"
    ),
}
CLASS_MAP = {"R": 1, "NR": 0}
PATHWAY_FEATURE = "HALLMARK_TNFA_SIGNALING_VIA_NFKB-CD16 Mono"


def download_sources(directory: Path) -> dict:
    manifest = {}
    for key, url in SOURCES.items():
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "CellForge-research-validation/1.0"},
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = response.read()
        destination = directory / SOURCE_PATHS[key]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        manifest[key] = {
            "url": url,
            "relative_path": SOURCE_PATHS[key],
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
    return manifest


def prepare_primary(path: Path) -> tuple[pd.DataFrame, pd.Series, dict]:
    source = pd.read_csv(path).drop(columns=["Unnamed: 0"], errors="ignore")
    if "Patient_ID" not in source or "response_1m_or_3m" not in source:
        raise ValueError("Primary cohort schema differs from the published feature table")
    patient_ids = source["Patient_ID"].astype("string").str.strip()
    if patient_ids.isna().any() or patient_ids.eq("").any():
        raise ValueError("Primary cohort contains a missing or blank Patient_ID")
    if patient_ids.duplicated().any():
        raise ValueError("Primary cohort contains repeated patient identifiers")
    source["Patient_ID"] = patient_ids
    source["response_1m_or_3m"] = source["response_1m_or_3m"].astype("string").str.strip()
    if source["response_1m_or_3m"].isna().any() or not set(
        source["response_1m_or_3m"].unique()
    ).issubset(CLASS_MAP):
        raise ValueError("Primary cohort contains missing or unmapped response labels")
    source = source.set_index("Patient_ID")
    source = source.loc[~source.index.isin(BAD_PRIMARY_IDS)].copy()
    y = source["response_1m_or_3m"].map(CLASS_MAP)
    X = source.drop(columns=["response_1m_or_3m", "Bcategory_number"], errors="ignore")
    if "Bcategory" in X:
        X["Bcategory"] = X["Bcategory"].map(
            {"not_defined": 0.0, "malignant": -1.0, "healthy_like": 1.0}
        )
    X = X.apply(pd.to_numeric, errors="coerce")
    X = X.replace([np.inf, -np.inf], np.nan)
    complete = X.notna().all(axis=1) & y.notna()
    rows_before_complete_case = int(len(X))
    X = X.loc[complete].copy()
    y = y.loc[X.index].astype(int)
    if y.nunique() != 2 or len(X) < 30:
        raise ValueError("Primary cohort is too small or lacks both response classes")
    return X, y, {
        "source_rows_after_quality_exclusions": rows_before_complete_case,
        "low_quality_exclusions": sorted(BAD_PRIMARY_IDS),
        "rows_dropped_for_missing_or_invalid_values": rows_before_complete_case - len(X),
        "analysis_rows": int(len(X)),
        "class_counts": {"NR": int((y == 0).sum()), "R": int((y == 1).sum())},
        "unique_patient_ids": int(X.index.nunique()),
    }


def prepare_external(
    frequency_path: Path,
    group_path: Path,
    pathway_path: Path,
    primary_columns: list[str],
    include_pathway: bool,
) -> tuple[pd.DataFrame, pd.Series, dict]:
    freq = pd.read_csv(frequency_path)
    if "sample_id" not in freq.columns:
        raise ValueError("External cohort is missing sample_id")
    sample_ids = freq["sample_id"].astype("string").str.strip()
    if sample_ids.isna().any() or sample_ids.eq("").any():
        raise ValueError("External cohort contains a missing or blank sample_id")
    if sample_ids.duplicated().any():
        raise ValueError("External cohort has duplicate sample_id values")
    freq["sample_id"] = sample_ids
    freq = freq.set_index("sample_id")
    y = freq["response"].map(CLASS_MAP)
    if y.isna().any():
        raise ValueError("External cohort has an unmapped response label")
    product_counts = (
        freq["Product"].value_counts(dropna=False).astype(int).to_dict()
        if "Product" in freq else {}
    )
    freq = freq.drop(columns=["response", "Product"], errors="ignore")
    freq = freq.drop(columns=["B"], errors="ignore")

    groups = pd.read_csv(group_path)
    required_group_cols = {"patient_alias", "cell_type", "abundance"}
    if not required_group_cols.issubset(groups.columns):
        raise ValueError("External cell-group abundance file has an unexpected schema")
    group_df = (
        groups[["patient_alias", "cell_type", "abundance"]]
        .groupby(["patient_alias", "cell_type"])["abundance"]
        .sum()
        .unstack(fill_value=0)
    )
    group_df.index = group_df.index.rename("sample_id")
    group_df = group_df.rename(columns={"myeloid": "Myeloid"}) / 100.0

    pathway = pd.read_csv(pathway_path)
    required_path_cols = {"cell_type", "zscore", "cleaned_pathways", "Patient"}
    if not required_path_cols.issubset(pathway.columns):
        raise ValueError("External myeloid pathway file has an unexpected schema")
    pathway["cell_type"] = pathway["cell_type"].astype(str).apply(
        lambda value: " ".join(value.split(".")[::-1])
    )
    pathway["feature"] = pathway["cleaned_pathways"] + "-" + pathway["cell_type"]
    pathway_wide = (
        pathway[["Patient", "zscore", "feature"]]
        .groupby(["Patient", "feature"])["zscore"]
        .sum()
        .unstack()
    )

    def normalize_patient_id(value: str) -> str:
        match = re.search(r"(\d+)$", str(value))
        if not match:
            raise ValueError(f"Unrecognized external patient alias: {value}")
        return f"Patient{int(match.group(1))}-Baseline"

    pathway_wide.index = [normalize_patient_id(v) for v in pathway_wide.index]
    pathway_wide.index.name = "sample_id"

    external = pd.concat(
        [freq, group_df, pathway_wide[[PATHWAY_FEATURE]]],
        axis=1,
    )
    column_mapping = {
        "CD4.CM": "CD4_CM",
        "CD4.EM": "CD4_EM",
        "CD4.Naive": "CD4_Naive",
        "Cycling": "Cycling_Tcells",
        "NK.dim": "NK_dim",
        "NK.bright": "NK_bright",
        "CD14 Mono": "CD14_Mono",
        "Inter Mono": "Inter_Mono",
        "CD16 Mono": "CD16_Mono",
        "pDC": "pDCs",
        "B": "B_lymphocytes",
    }
    external = external.rename(columns=column_mapping)
    required_derived = {
        "CD16_Mono", "CD14_Mono", "Inter_Mono",
        "NK_bright", "NK_dim", "NKT",
    }
    if not required_derived.issubset(external.columns):
        raise ValueError("External cohort lacks required derived-feature source columns")
    external["CD16_to_CD14_ratio"] = external["CD16_Mono"] / external["CD14_Mono"]
    external["CD16_to_int_ratio"] = external["CD16_Mono"] / external["Inter_Mono"]
    external["Nkcells"] = external["NKT"] * (
        external["NK_bright"] + external["NK_dim"]
    )
    if not include_pathway:
        external = external.drop(columns=[PATHWAY_FEATURE], errors="ignore")
    else:
        external = external.rename(
            columns={PATHWAY_FEATURE: "TNF_via_NFKB_CD16_Mono"}
        )

    common = sorted(set(primary_columns).intersection(external.columns))
    if len(common) < 5:
        raise ValueError(f"Only {len(common)} common features after harmonization")
    X = external[common].apply(pd.to_numeric, errors="coerce")
    X = X.replace([np.inf, -np.inf], np.nan)
    y = y.loc[X.index].astype(int)
    if X.index.nunique() != len(X) or y.nunique() != 2:
        raise ValueError("External cohort is not patient-unique or lacks both classes")
    if set(X.index.astype(str)) != set(y.index.astype(str)):
        raise ValueError("External features and response labels are not aligned one-to-one")
    return X, y, {
        "analysis_rows": int(len(X)),
        "class_counts": {"NR": int((y == 0).sum()), "R": int((y == 1).sum())},
        "unique_patient_ids": int(X.index.nunique()),
        "product_metadata_counts_not_used_as_predictors": product_counts,
        "features": common,
        "pathway_feature_included": include_pathway,
    }


def make_search(n_features: int, random_state: int) -> GridSearchCV:
    candidate_k = sorted({min(3, n_features), min(5, n_features), min(8, n_features)})
    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("select", SelectKBest(score_func=f_classif)),
            ("classifier", LogisticRegression(solver="liblinear", max_iter=5000)),
        ]
    )
    inner_cv = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=random_state)
    return GridSearchCV(
        estimator=pipeline,
        param_grid={
            "select__k": candidate_k + ["all"],
            "classifier__C": [0.01, 0.1, 1.0, 10.0, 100.0],
            "classifier__class_weight": [None, "balanced"],
        },
        scoring="roc_auc",
        cv=inner_cv,
        n_jobs=-1,
        refit=True,
    )


def nested_primary_auc(X: pd.DataFrame, y: pd.Series, random_state: int) -> float:
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=random_state)
    probabilities = np.full(len(y), np.nan, dtype=float)
    groups = X.index.astype(str)
    for train_idx, test_idx in outer.split(X, y, groups=groups):
        if set(groups[train_idx]).intersection(set(groups[test_idx])):
            raise RuntimeError("Patient-level leakage detected in primary-cohort CV")
        search = make_search(X.shape[1], random_state + int(train_idx[0]))
        search.fit(
            X.iloc[train_idx], y.iloc[train_idx], groups=groups[train_idx]
        )
        probabilities[test_idx] = search.predict_proba(X.iloc[test_idx])[:, 1]
    if not np.isfinite(probabilities).all():
        raise RuntimeError("Nested cross-validation did not produce all patient predictions")
    return float(roc_auc_score(y, probabilities))


def stratified_auc_interval(
    y_true: np.ndarray,
    scores: np.ndarray,
    seed: int = 2026,
    repetitions: int = 3000,
) -> list[float]:
    positives = np.flatnonzero(y_true == 1)
    negatives = np.flatnonzero(y_true == 0)
    if not len(positives) or not len(negatives):
        raise ValueError("AUC interval requires both outcome classes")
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(repetitions):
        idx = np.concatenate(
            [
                rng.choice(positives, size=len(positives), replace=True),
                rng.choice(negatives, size=len(negatives), replace=True),
            ]
        )
        if len(np.unique(y_true[idx])) == 2:
            values.append(float(roc_auc_score(y_true[idx], scores[idx])))
    return [
        float(np.quantile(values, 0.025)),
        float(np.quantile(values, 0.975)),
    ]


def evaluate_configuration(
    X: pd.DataFrame,
    y: pd.Series,
    X_external: pd.DataFrame,
    y_external: pd.Series,
    include_pathway: bool,
) -> dict:
    internal_auc = nested_primary_auc(X, y, random_state=42)
    search = make_search(X.shape[1], random_state=42)
    search.fit(X, y, groups=X.index.astype(str))
    probability = search.predict_proba(X_external)[:, 1]
    predicted = (probability >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(
        y_external, predicted, labels=[0, 1]
    ).ravel()
    exact_id_overlap = set(X.index.astype(str)).intersection(
        set(X_external.index.astype(str))
    )
    return {
        "feature_set": (
            "cell_frequencies_plus_TNFA_pathway"
            if include_pathway else "cell_frequencies_only"
        ),
        "cohort_independence_audit": {
            "exact_normalized_id_overlap_count": int(len(exact_id_overlap)),
            "canonical_cross_study_identity_reconciliation": (
                "not_verified; public source aliases do not share a canonical patient key"
            ),
            "interpretation": "zero exact string collisions are not proof of no cross-study patient overlap",
        },
        "n_features": int(X.shape[1]),
        "features": list(X.columns),
        "nested_primary_patient_level_cv_auc": round(internal_auc, 4),
        "best_params_primary_only": search.best_params_,
        "external_validation": {
            "n": int(len(y_external)),
            "responders": int((y_external == 1).sum()),
            "non_responders": int((y_external == 0).sum()),
            "roc_auc": round(float(roc_auc_score(y_external, probability)), 4),
            "roc_auc_stratified_bootstrap_95pct_ci": [
                round(v, 4)
                for v in stratified_auc_interval(
                    y_external.to_numpy(), probability
                )
            ],
            "balanced_accuracy_at_0_5": round(
                float(balanced_accuracy_score(y_external, predicted)), 4
            ),
            "accuracy_at_0_5": round(
                float(accuracy_score(y_external, predicted)), 4
            ),
            "sensitivity_at_0_5": round(
                float(recall_score(y_external, predicted, zero_division=0)), 4
            ),
            "specificity_at_0_5": (
                round(float(tn / (tn + fp)), 4) if (tn + fp) else None
            ),
            "precision_at_0_5": round(
                float(precision_score(y_external, predicted, zero_division=0)), 4
            ),
            "brier_score": round(
                float(brier_score_loss(y_external, probability)), 4
            ),
            "confusion_matrix": {
                "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)
            },
        },
    }


def render_markdown(report: dict) -> str:
    lines = [
        "# Research-only real-cohort external validation",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "**Scope:** a separate PBMC immune-cell-composition response baseline. "
        "This does **not** validate the CellForge v2 HLA/antigen response model, "
        "which uses a different feature schema.",
        "",
        "## Cohort and provenance audit",
        "",
        f"- Primary cohort: {report['cohorts']['primary']['analysis_rows']} patients "
        "after the source notebook's six low-quality exclusions and complete-case filtering.",
        f"- Primary response counts: {report['cohorts']['primary']['class_counts']}.",
        f"- External Haradhvala cohort: {report['cohorts']['external']['analysis_rows']} unique patients.",
        f"- External response counts: {report['cohorts']['external']['class_counts']}.",
        "- Primary patient IDs and external sample IDs are checked for missingness and duplicates.",
        "- External features and labels must align one-to-one; nested primary CV is grouped by patient.",
        "- Exact normalized ID collisions are counted, but canonical cross-study identity reconciliation remains unverified.",
        "- Source repository licensing/redistribution terms were not identified; use is restricted "
        "to this research workflow pending rights review.",
        "",
        "## Feature-aligned evaluations",
        "",
    ]
    for result in report["results"]:
        ext = result["external_validation"]
        lines += [
            f"### {result['feature_set']}",
            "",
            f"- Features: {result['n_features']}",
            f"- Nested patient-level primary-cohort CV AUC: "
            f"{result['nested_primary_patient_level_cv_auc']}",
            f"- Haradhvala external ROC-AUC: {ext['roc_auc']} "
            f"(stratified bootstrap 95% CI {ext['roc_auc_stratified_bootstrap_95pct_ci']})",
            f"- Exact sample-ID collision count: {result['cohort_independence_audit']['exact_normalized_id_overlap_count']}; "
            "canonical cross-study de-duplication is not verified.",
            f"- Balanced accuracy at 0.5: {ext['balanced_accuracy_at_0_5']}",
            f"- Brier score: {ext['brier_score']}",
            f"- Confusion matrix: {ext['confusion_matrix']}",
            "",
        ]
    lines += [
        "## Interpretation limits",
        "",
        "- These are small, research-only cohorts and results are exploratory.",
        "- The external cohort has 20 patients; confidence intervals are expected to be wide.",
        "- Zero exact alias collisions do not prove cross-study patient independence; canonical identity reconciliation is unavailable.",
        "- This assay-specific model is not interchangeable with the synthetic HLA/antigen model.",
        "- No clinical-use claim, medical alert, or treatment recommendation is supported.",
        "",
        "## Input file SHA-256",
        "",
        "| Source file | Bytes | SHA-256 |",
        "|---|---:|---|",
    ]
    for name, metadata in report["source_files"].items():
        lines.append(
            f"| {name} | {metadata['bytes']} | {metadata['sha256']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="real-cohort-evidence")
    args = parser.parse_args()
    output_dir = Path(args.out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cellforge-real-cohort-") as tmp:
        tmp_dir = Path(tmp)
        source_files = download_sources(tmp_dir)
        primary_X, primary_y, primary_info = prepare_primary(
            tmp_dir / SOURCE_PATHS["primary_features"]
        )
        results = []
        external_info = None
        for include_pathway in (False, True):
            external_X, external_y, current_external_info = prepare_external(
                tmp_dir / SOURCE_PATHS["external_cell_frequency"],
                tmp_dir / SOURCE_PATHS["external_group_abundance"],
                tmp_dir / SOURCE_PATHS["external_myeloid_pathways"],
                list(primary_X.columns),
                include_pathway,
            )
            common = sorted(set(primary_X.columns).intersection(external_X.columns))
            results.append(
                evaluate_configuration(
                    primary_X[common],
                    primary_y,
                    external_X[common],
                    external_y,
                    include_pathway,
                )
            )
            if external_info is None:
                external_info = current_external_info

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "study": {
            "primary_accession": "GSE267097",
            "primary_publication_doi": "10.1158/0008-5472.CAN-25-3596",
            "external_cohort": "Haradhvala et al. 20-patient PBMC cohort; canonical identity reconciliation not verified",
            "source_repository": "https://github.com/AmitLab/CAR_T",
            "data_license": (
                "No explicit license identified in the source repository; "
                "redistribution not performed."
            ),
        },
        "cohorts": {"primary": primary_info, "external": external_info},
        "source_files": source_files,
        "results": results,
        "explicit_non_claims": [
            "does_not_validate_CellForge_v2_HLA_antigen_model",
            "does_not_validate_CRS_ICANS_ICAHT_predictions",
            "not_for_clinical_use",
        ],
    }
    (output_dir / "real_cohort_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (output_dir / "REAL_COHORT_REPORT.md").write_text(
        render_markdown(report), encoding="utf-8"
    )
    print(json.dumps({
        "primary_n": primary_info["analysis_rows"],
        "external_n": external_info["analysis_rows"],
        "results": [
            {
                "feature_set": result["feature_set"],
                "external_auc": result["external_validation"]["roc_auc"],
                "external_auc_ci": result["external_validation"][
                    "roc_auc_stratified_bootstrap_95pct_ci"
                ],
                "primary_nested_auc": result["nested_primary_patient_level_cv_auc"],
            }
            for result in results
        ],
        "source_files": source_files,
        "report_dir": str(output_dir),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Separate, research-only GSE325315 cfRNA response baseline. Never validates v2."""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import re

import joblib
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SOURCE_REPO = "conorloy/cfRNA_CAR_T"
SOURCE_COMMIT = "d77d13bd58171b93383536d457bae50777a0755e"
BASE = "https://raw.githubusercontent.com/" + SOURCE_REPO + "/" + SOURCE_COMMIT
SOURCES = {
    "raw_counts": BASE + "/data/counts/counts_raw_cart_paper.tsv.gz",
    "metadata": BASE + "/data/metadata/sample_metadata.tsv",
    "gene_sets": BASE + "/utils/genesets.yaml",
}
EXPECTED_METADATA_SHA256 = "e93660230d96e2004389cc4bfd8f3dbb8e2f7f04a85ae8ea842597b521b6e7d1"
EXPECTED = {
    "Cohort 1": (28, 17, 11, "leuk"),
    "Cohort 2": (28, 22, 6, "PRE"),
    "Cohort 3": (35, 25, 10, "PRE"),
}
C_GRID = np.logspace(-2, 2, 15)
_LOGISTIC_PARAMS = inspect.signature(LogisticRegression).parameters
if "alpha" in _LOGISTIC_PARAMS:
    # scikit-learn >= 1.10: C is deprecated; alpha is its reciprocal and
    # newton-cd supports L1 without the deprecated liblinear solver.
    REGULARIZATION_PARAMETER = "alpha"
    REGULARIZATION_GRID = np.sort(1.0 / C_GRID)
    LOGISTIC_OPTIONS = {"alpha": 1.0, "l1_ratio": 1.0, "solver": "newton-cd"}
elif "l1_ratio" in _LOGISTIC_PARAMS:
    # scikit-learn 1.8–1.9: use l1_ratio rather than the deprecated penalty arg.
    REGULARIZATION_PARAMETER = "C"
    REGULARIZATION_GRID = C_GRID
    LOGISTIC_OPTIONS = {"C": 1.0, "l1_ratio": 1.0, "solver": "liblinear"}
else:
    # Compatibility with older supported scikit-learn releases.
    REGULARIZATION_PARAMETER = "C"
    REGULARIZATION_GRID = C_GRID
    LOGISTIC_OPTIONS = {"C": 1.0, "penalty": "l1", "solver": "liblinear"}


def download(url: str, dest: Path) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "CellForge-GSE325315/1.0"})
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = response.read()
    dest.write_bytes(payload)
    return {"url": url, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def parse_gene_sets(raw: str) -> dict[str, list[str]]:
    sets = {}
    for name in ("LN", "FMAC", "TEX"):
        match = re.search(
            r"(?m)^" + name + r":\s*.*?^\s+ensembl:\s*\[([^\]]+)\]",
            raw, flags=re.DOTALL,
        )
        if not match:
            raise ValueError("Missing author gene set: " + name)
        genes = re.findall(r"ENSG[0-9]+\.[0-9]+", match.group(1))
        if not genes or len(genes) != len(set(genes)):
            raise ValueError("Empty or duplicate gene IDs in " + name)
        sets[name] = genes
    return sets


def validate_inputs(counts_path: Path, metadata_path: Path, gene_sets_raw: str):
    meta = pd.read_csv(metadata_path, sep="\t", dtype={"sample_id": "string"})
    required = {"sample_id", "cohort", "timepoint", "response"}
    if not required.issubset(meta.columns):
        raise ValueError("Missing required metadata columns")
    if len(meta) != 91 or meta["sample_id"].isna().any() or meta["sample_id"].duplicated().any():
        raise ValueError("Expected 91 unique non-missing sample IDs")
    if not set(meta["response"].unique()).issubset({"R", "NR"}):
        raise ValueError("Unexpected response labels")
    audit = {}
    for cohort, (n, r, nr, tp) in EXPECTED.items():
        subset = meta.loc[meta.cohort == cohort]
        counts = subset.response.value_counts().to_dict()
        observed = (len(subset), counts.get("R", 0), counts.get("NR", 0), sorted(subset.timepoint.unique()))
        if observed != (n, r, nr, [tp]):
            raise ValueError("Cohort metadata do not match source manifest: " + cohort)
        audit[cohort] = {"n": n, "R": r, "NR": nr, "timepoint": tp}

    matrix = pd.read_csv(counts_path, sep="\t", index_col=0, compression="gzip")
    if len(matrix) != 60708 or matrix.index.has_duplicates or matrix.columns.has_duplicates:
        raise ValueError("Raw matrix shape or identifiers differ from the 60,708 x 91 source contract")
    if set(map(str, matrix.columns)) != set(meta.sample_id.astype(str)):
        raise ValueError("Matrix library IDs do not exactly match the 91 metadata sample IDs")
    matrix = matrix.loc[:, meta.sample_id.astype(str)].apply(pd.to_numeric, errors="raise")
    values = matrix.to_numpy(dtype=np.float64)
    if not np.isfinite(values).all() or (values < 0).any() or not np.allclose(values, np.round(values)):
        raise ValueError("Raw count matrix contains invalid values")
    library_sizes = matrix.sum(axis=0)
    if (library_sizes <= 0).any():
        raise ValueError("Zero-size sequencing library detected")
    gene_sets = parse_gene_sets(gene_sets_raw)
    for name, genes in gene_sets.items():
        missing = sorted(set(genes) - set(matrix.index))
        if missing:
            raise ValueError("Gene-set features absent from matrix: " + name + ": " + str(missing))
    audit_summary = {
        "sample_count": len(meta), "gene_count": len(matrix),
        "cohort_summary": audit, "unique_sample_ids": True,
        "matrix_sample_set_exact_match": True, "nonnegative_integer_counts": True,
        "gene_set_sizes": {k: len(v) for k, v in gene_sets.items()},
        "patient_identity_scope": "public pseudonymous subject/sample aliases only",
    }
    return matrix, meta, gene_sets, audit_summary


def log2_cpm(counts: pd.DataFrame) -> pd.DataFrame:
    """Independent per-library normalization; no parameters estimated across train/test."""
    cpm = counts.divide(counts.sum(axis=0), axis="columns") * 1_000_000.0
    return np.log2(cpm + 0.5).T


def bootstrap_auc(y: np.ndarray, p: np.ndarray, seed: int = 20261217, n: int = 2000):
    rng = np.random.default_rng(seed)
    pos, neg = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    auc = []
    for _ in range(n):
        idx = np.r_[rng.choice(pos, len(pos), replace=True), rng.choice(neg, len(neg), replace=True)]
        auc.append(roc_auc_score(y[idx], p[idx]))
    lo, hi = np.quantile(auc, [0.025, 0.975])
    return [round(float(lo), 4), round(float(hi), 4)]


def evaluate(
    X: pd.DataFrame,
    meta: pd.DataFrame,
    genes: list[str],
    train_cohorts: tuple[str, ...],
    model_artifact_path: Path | None = None,
):
    train = meta.cohort.isin(train_cohorts)
    test = meta.cohort.eq("Cohort 3")
    if (train & test).any() or not train.any() or not test.any():
        raise ValueError("Training/holdout split invalid or overlapping")
    train_meta, test_meta = meta.loc[train], meta.loc[test]
    y_train = train_meta.response.map({"NR": 0, "R": 1}).to_numpy(dtype=int)
    y_test = test_meta.response.map({"NR": 0, "R": 1}).to_numpy(dtype=int)
    n_splits = min(5, int(np.bincount(y_train).min()))
    if n_splits < 2:
        raise ValueError("Not enough training members per class for inner validation")
    model = make_pipeline(
        StandardScaler(),
        LogisticRegression(
            **LOGISTIC_OPTIONS,
            class_weight="balanced",
            max_iter=10000,
            random_state=42,
        ),
    )
    cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    parameter_key = "logisticregression__" + REGULARIZATION_PARAMETER
    search = GridSearchCV(
        model, {parameter_key: REGULARIZATION_GRID}, scoring="roc_auc",
        cv=cv, n_jobs=1, refit=True,
    )
    search.fit(X.loc[train_meta.sample_id.astype(str), genes], y_train)
    probabilities = search.predict_proba(X.loc[test_meta.sample_id.astype(str), genes])[:, 1]
    pred = (probabilities >= 0.5).astype(int)
    tn = int(((y_test == 0) & (pred == 0)).sum())
    fp = int(((y_test == 0) & (pred == 1)).sum())
    fn = int(((y_test == 1) & (pred == 0)).sum())
    tp = int(((y_test == 1) & (pred == 1)).sum())
    auc = float(roc_auc_score(y_test, probabilities))
    brier = float(brier_score_loss(y_test, probabilities))
    prevalence_brier = float(brier_score_loss(y_test, np.repeat(y_train.mean(), len(y_test))))
    metrics = {
        "train_cohorts": list(train_cohorts), "test_cohort": "Cohort 3",
        "train_n": len(y_train), "test_n": len(y_test),
        "train_counts": {"R": int(y_train.sum()), "NR": int(len(y_train) - y_train.sum())},
        "test_counts": {"R": int(y_test.sum()), "NR": int(len(y_test) - y_test.sum())},
        "inner_cv_folds": n_splits,
        "regularization_parameter": REGULARIZATION_PARAMETER,
        "best_regularization_value": float(search.best_params_[parameter_key]),
        "best_inner_cv_auc": round(float(search.best_score_), 4),
        "roc_auc": round(auc, 4), "roc_auc_bootstrap_95_ci": bootstrap_auc(y_test, probabilities),
        "accuracy_at_0_5": round(float(accuracy_score(y_test, pred)), 4),
        "balanced_accuracy_at_0_5": round(float(balanced_accuracy_score(y_test, pred)), 4),
        "sensitivity_at_0_5": round(float(tp / (tp + fn)) if tp + fn else 0.0, 4),
        "specificity_at_0_5": round(float(tn / (tn + fp)) if tn + fp else 0.0, 4),
        "brier_score": round(brier, 4), "brier_train_prevalence_baseline": round(prevalence_brier, 4),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "patient_overlap_count": 0, "test_used_for_tuning": False,
        "feature_count": len(genes), "clinical_use_allowed": False,
        "treatment_decision_support_allowed": False, "research_only": True,
    }
    if model_artifact_path is not None:
        model_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        bundle = {
            "model": search.best_estimator_,
            "feature_columns": list(genes),
            "model_family": "L1_logistic_regression",
            "model_track": "gse325315_cfrna_lbcl_research_only",
            "training_cohorts": list(train_cohorts),
            "holdout_cohort_excluded_from_fit_and_tuning": "Cohort 3",
            "input_transform": "per-sample library-size log2(CPM + 0.5)",
            "model_input_semantics": "pre-infusion cfRNA gene-level expression; not surface antigen density or HLA genotype",
            "standardization": "StandardScaler contained inside fitted sklearn Pipeline",
            "evaluation": metrics,
            "governance": {
                "research_only": True,
                "clinical_use_allowed": False,
                "treatment_decision_support_allowed": False,
                "cellforge_v2_validation": False,
            },
        }
        joblib.dump(bundle, model_artifact_path, compress=3)
        metrics["model_artifact"] = {
            "file": model_artifact_path.name,
            "bytes": model_artifact_path.stat().st_size,
            "sha256": hashlib.sha256(model_artifact_path.read_bytes()).hexdigest(),
            "serialization": "joblib",
            "governance": "research_only_not_loaded_by_clinical_api",
        }
    return metrics


def run(out_dir: Path):
    with tempfile.TemporaryDirectory(prefix="cellforge-gse325315-") as temp:
        temp = Path(temp)
        paths = {k: temp / name for k, name in {
            "raw_counts": "counts_raw_cart_paper.tsv.gz",
            "metadata": "sample_metadata.tsv", "gene_sets": "genesets.yaml",
        }.items()}
        fingerprints = {k: download(url, paths[k]) for k, url in SOURCES.items()}
        if fingerprints["metadata"]["sha256"] != EXPECTED_METADATA_SHA256:
            raise ValueError("Author metadata SHA-256 mismatch")
        counts, meta, gene_sets, audit = validate_inputs(
            paths["raw_counts"], paths["metadata"], paths["gene_sets"].read_text(encoding="utf-8")
        )
        expression = log2_cpm(counts)
        expression.index = meta.sample_id.astype(str).tolist()
        out_dir.mkdir(parents=True, exist_ok=True)
        model_dir = out_dir / "models"
        evaluations = {}
        for name, genes in gene_sets.items():
            primary_key = name + "_C1_C2_to_C3"
            sensitivity_key = name + "_C2_PRE_only_to_C3"
            evaluations[primary_key] = evaluate(
                expression, meta, genes, ("Cohort 1", "Cohort 2"),
                model_artifact_path=model_dir / (primary_key + ".joblib"),
            )
            evaluations[sensitivity_key] = evaluate(
                expression, meta, genes, ("Cohort 2",),
                model_artifact_path=model_dir / (sensitivity_key + ".joblib"),
            )
        manifest = {
            "accession": "GSE325315",
            "title": "Cell-free RNA signatures derived from the tumor microenvironment predict outcomes of CAR-T therapy in large B-cell lymphoma",
            "publication_doi": "10.1016/j.xcrm.2026.103176",
            "source_repository": "https://github.com/" + SOURCE_REPO,
            "source_commit": SOURCE_COMMIT,
            "source_fingerprints": fingerprints,
            "data_audit": audit,
            "normalization": "per-sample library-size log2(CPM + 0.5); a CellForge research adaptation, not exact author TMM reproduction",
            "model_artifact_policy": "six separate joblib pipelines; trained only on declared discovery cohorts; outputs research_only; never loaded by the production or v2 clinical API",
            "model_artifact_count": 6,
            "model_artifacts_research_only": True,
            "raw_files_committed": False,
            "reuse_note": "No raw matrix redistribution by CellForge; review source-data terms before reuse outside research evaluation.",
        }
        result = {
            "status": "evaluated", "model_scope": "separate_cfRNA_research_baseline",
            "research_only": True, "clinical_use_allowed": False,
            "treatment_decision_support_allowed": False, "evaluations": evaluations,
            "limitations": [
                "cfRNA is not HLA genotype or calibrated cell-surface antigen density",
                "does not validate or replace CellForge v2",
                "Cohort 3 is a locked within-study holdout, not proven multicenter external validation",
                "Cohorts 1 and 2 have different collection timepoints; Cohort-2-only analysis is a same-timepoint sensitivity analysis",
                "public aliases do not provide cross-study canonical identity reconciliation",
                "binary response endpoint only; no PFS model or clinical-use claim",
            ],
        }
        (out_dir / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (out_dir / "evaluation.json").write_text(json.dumps(result, indent=2) + "\n")
        rows = ["# GSE325315 cfRNA research-only evaluation", "",
                "Separate assay-specific research model; not a validation of CellForge v2.", "",
                "| Evaluation | Train n | Holdout n | AUC | Bootstrap 95% CI | Brier |",
                "|---|---:|---:|---:|---:|---:|"]
        for key, metrics in evaluations.items():
            rows.append("| {0} | {1} | {2} | {3:.4f} | {4[0]:.4f}–{4[1]:.4f} | {5:.4f} |".format(
                key, metrics["train_n"], metrics["test_n"], metrics["roc_auc"],
                metrics["roc_auc_bootstrap_95_ci"], metrics["brier_score"]))
        rows += ["", "## Scope limits", ""] + ["- " + item for item in result["limitations"]]
        rows += ["", "Six fitted research-only model bundles are written to models/ with SHA-256 hashes in evaluation.json. They are not loaded by the product clinical API."]
        rows += ["Raw count files are fetched into a temporary directory and are not committed."]
        (out_dir / "evaluation.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=Path("gse325315-cfrna-evidence"))
    args = parser.parse_args()
    result = run(args.out_dir)
    print(json.dumps({
        "status": result["status"], "out_dir": str(args.out_dir),
        "evaluations": {k: {"auc": v["roc_auc"], "ci": v["roc_auc_bootstrap_95_ci"]}
                        for k, v in result["evaluations"].items()},
    }, indent=2))


if __name__ == "__main__":
    main()

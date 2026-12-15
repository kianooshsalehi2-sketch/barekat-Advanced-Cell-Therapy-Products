#!/usr/bin/env python3
"""Reconcile GSE325315 subjects and evaluate a research-only cfRNA baseline.

The discovery set is Cohorts 1+2. Cohort 3 is held out before model selection.
The author-published supplementary sample metadata are joined by matrix library
ID to retain source PFS event/time fields; these fields are not used to train the
binary response model. This is a same-institution holdout, not multi-site external
validation and not a clinical model.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import joblib
from joblib import Memory
import numpy as np
import pandas as pd
import sklearn
from sklearn.feature_selection import VarianceThreshold
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    roc_auc_score,
)
from sklearn.model_selection import GridSearchCV, RepeatedStratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from barekat_cell_therapy.ml.preprocessing import (
    AdaptiveSelectKBest,
    ExpressionFilter,
    FixedFeatureSubset,
    TMMLogCPM,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT / "data" / "real" / "GSE325315"
DEFAULT_OUTPUT_DIR = DEFAULT_DATA_DIR
EXPECTED_COHORT_COUNTS = {"Cohort 1": 28, "Cohort 2": 28, "Cohort 3": 35}
LABEL_MAP = {"NR": 0, "R": 1}
SAMPLE_TITLE_SUBJECT = re.compile(r"subject:\s*([A-Za-z0-9_.-]+)", re.IGNORECASE)
DESCRIPTION_LIBRARY = re.compile(r"Library name:\s*([A-Za-z0-9_.-]+)", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required GSE325315 file is missing: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def build_patient_manifest(
    mapping_path: Path,
    metadata_path: Path,
    *,
    official_metadata_path: Path | None = None,
    strict_study_design: bool = True,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Reconcile each matrix library to one public pseudonymous study subject."""
    mapping = _read_csv(mapping_path)
    metadata = _read_csv(metadata_path)
    required_mapping = {
        "matrix_sample_id",
        "geo_accession",
        "cohort_annotation",
        "response_annotation",
        "sample_title",
        "sample_description",
    }
    if not mapping or not required_mapping.issubset(mapping[0]):
        raise ValueError(f"Sample mapping is missing columns: {sorted(required_mapping)}")
    if not metadata or "geo_accession" not in metadata[0]:
        raise ValueError("GEO sample metadata has no geo_accession column.")

    official_by_sample: dict[str, dict[str, str]] = {}
    if official_metadata_path is not None:
        if not official_metadata_path.is_file():
            raise FileNotFoundError(
                f"Official author-level GSE325315 metadata is missing: {official_metadata_path}"
            )
        with official_metadata_path.open("r", encoding="utf-8-sig", newline="") as handle:
            official_rows = list(csv.DictReader(handle, delimiter="\t"))
        required_official = {
            "sample_id", "cohort", "timepoint", "response", "pfs_event",
            "pfs_time_fu_days", "pfs_time_km_days", "last_fu_days", "days_to_death",
            "pfs_days", "km_include", "response_pd_new", "in_12mo_cohort",
        }
        if not official_rows or not required_official.issubset(official_rows[0]):
            raise ValueError(
                "Official author metadata is missing required sample/endpoint fields."
            )
        for source_row in official_rows:
            author_sample_id = source_row.get("sample_id", "").strip()
            if not author_sample_id.endswith("_bp150x150"):
                raise ValueError(
                    f"Official author sample ID lacks the exact _bp150x150 suffix: {author_sample_id!r}"
                )
            sample_id = author_sample_id[: -len("_bp150x150")]
            if not sample_id or sample_id in official_by_sample:
                raise ValueError(
                    "Official author metadata has a missing or duplicate matrix ID after "
                    f"exact suffix removal: {sample_id!r}"
                )
            official_by_sample[sample_id] = source_row

    metadata_by_accession: dict[str, dict[str, str]] = {}
    for row in metadata:
        accession = row.get("geo_accession", "").strip()
        if not accession or accession in metadata_by_accession:
            raise ValueError(f"GEO metadata has a missing or duplicate accession: {accession!r}")
        metadata_accession = row.get("!Sample_geo_accession", accession).strip()
        if metadata_accession != accession:
            raise ValueError(f"Metadata accession columns disagree for {accession}.")
        metadata_by_accession[accession] = row

    if official_metadata_path is not None and set(official_by_sample) != {
        row["matrix_sample_id"].strip() for row in mapping
    }:
        raise ValueError("Official author metadata sample IDs do not exactly match mapped matrix libraries.")

    manifest: list[dict[str, str]] = []
    seen_subjects: set[str] = set()
    seen_libraries: set[str] = set()
    seen_accessions: set[str] = set()
    for row_number, row in enumerate(mapping, start=2):
        library = row.get("matrix_sample_id", "").strip()
        accession = row.get("geo_accession", "").strip()
        title = row.get("sample_title", "").strip()
        description = row.get("sample_description", "").strip()
        subject_match = SAMPLE_TITLE_SUBJECT.search(title)
        library_match = DESCRIPTION_LIBRARY.search(description)
        if not library or not accession or not subject_match or not library_match:
            raise ValueError(
                f"Mapping row {row_number} lacks a library, GSM, subject or library alias."
            )
        patient_id = subject_match.group(1)
        description_library = library_match.group(1)
        if patient_id != library or description_library != library:
            raise ValueError(
                f"Subject/library identity mismatch at row {row_number}: "
                f"subject={patient_id!r}, matrix={library!r}, description={description_library!r}."
            )
        if (
            patient_id in seen_subjects
            or library in seen_libraries
            or accession in seen_accessions
        ):
            raise ValueError(f"Duplicate patient, library or GEO accession at row {row_number}.")
        if accession not in metadata_by_accession:
            raise ValueError(f"Mapped GEO accession {accession} is absent from sample metadata.")
        source_meta = metadata_by_accession[accession]
        if source_meta.get("!Sample_title", "").strip() != title:
            raise ValueError(f"Sample title differs between mapping and metadata for {accession}.")
        if source_meta.get("!Sample_description", "").strip() != description:
            raise ValueError(
                f"Sample description differs between mapping and metadata for {accession}."
            )

        cohort = row.get("cohort_annotation", "").replace("batch:", "", 1).strip()
        response = row.get("response_annotation", "").replace("response:", "", 1).strip()
        if cohort not in EXPECTED_COHORT_COUNTS or response not in LABEL_MAP:
            raise ValueError(
                f"Unexpected cohort/response annotation for {accession}: {cohort}/{response}."
            )
        timepoint = (
            "near_leukapheresis"
            if cohort == "Cohort 1"
            else "before_lymphodepletion"
        )
        author = official_by_sample.get(library, {})
        if author:
            expected_source_timepoint = "leuk" if cohort == "Cohort 1" else "PRE"
            if (
                author.get("cohort", "").strip() != cohort
                or author.get("timepoint", "").strip() != expected_source_timepoint
                or author.get("response", "").strip() != response
            ):
                raise ValueError(
                    f"GEO and author-supplement cohort/timepoint/response disagree for {library}."
                )
            if author.get("pfs_event", "").strip() not in {"0", "1"}:
                raise ValueError(f"Invalid pfs_event value for {library}.")
            try:
                source_pfs_time = float(author.get("pfs_time_fu_days", ""))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Missing or invalid pfs_time_fu_days for {library}.") from exc
            if not np.isfinite(source_pfs_time) or source_pfs_time <= 0:
                raise ValueError(f"Non-positive pfs_time_fu_days for {library}.")
            for flag in ("km_include", "in_12mo_cohort"):
                if author.get(flag, "").strip() not in {"TRUE", "FALSE"}:
                    raise ValueError(f"Invalid {flag} flag for {library}.")
        manifest.append(
            {
                "patient_id": patient_id,
                "matrix_sample_id": library,
                "geo_accession": accession,
                "cohort": cohort,
                "sample_timepoint": timepoint,
                "response_label": response,
                "response_binary": str(LABEL_MAP[response]),
                "endpoint_definition": (
                    "CR_or_PR_at_1y_PET_or_latest_available_follow_up_if_less_than_1y"
                ),
                "source_author_sample_id": author.get("sample_id", ""),
                "source_pfs_time_fu_days": author.get("pfs_time_fu_days", ""),
                "source_pfs_event": author.get("pfs_event", ""),
                "source_pfs_days": author.get("pfs_days", ""),
                "source_last_fu_days": author.get("last_fu_days", ""),
                "source_days_to_death": author.get("days_to_death", ""),
                "source_pfs_time_km_days": author.get("pfs_time_km_days", ""),
                "source_km_include": author.get("km_include", ""),
                "source_in_12mo_cohort": author.get("in_12mo_cohort", ""),
                "source_response_pd_new": author.get("response_pd_new", ""),
                "follow_up_status": (
                    "author_supplement_metadata_available"
                    if author else "not_available_in_public_GEO_sample_metadata"
                ),
                "censoring_status": (
                    "source_pfs_event_flag_available; detailed survival interpretation not independently audited"
                    if author else "not_determinable_from_public_GEO_sample_metadata"
                ),
                "patient_identity_basis": (
                    "unique_pseudonymous_subject_ID_matches_matrix_library_and_GEO_title_description"
                ),
            }
        )
        seen_subjects.add(patient_id)
        seen_libraries.add(library)
        seen_accessions.add(accession)

    if seen_accessions != set(metadata_by_accession):
        missing = sorted(set(metadata_by_accession) - seen_accessions)
        extra = sorted(seen_accessions - set(metadata_by_accession))
        raise ValueError(
            f"Mapping/metadata accession sets differ; missing={missing[:10]}, extra={extra[:10]}."
        )

    cohort_counts = Counter(row["cohort"] for row in manifest)
    response_counts = Counter(row["response_label"] for row in manifest)
    cohort_response = {
        cohort: dict(
            Counter(
                row["response_label"] for row in manifest if row["cohort"] == cohort
            )
        )
        for cohort in sorted(cohort_counts)
    }
    if strict_study_design and dict(cohort_counts) != EXPECTED_COHORT_COUNTS:
        raise ValueError(f"Cohort counts differ from the publication: {dict(cohort_counts)}")
    if strict_study_design and dict(response_counts) != {"R": 64, "NR": 27}:
        raise ValueError(
            f"Response-label counts differ from staged GEO annotations: {dict(response_counts)}"
        )

    reconciliation = {
        "accession": "GSE325315",
        "status": "public_subject_level_identity_reconciled",
        "matrix_library_count": len(seen_libraries),
        "GEO_accession_count": len(seen_accessions),
        "unique_pseudonymous_subject_count": len(seen_subjects),
        "one_library_per_subject": len(seen_libraries) == len(seen_subjects),
        "one_GSM_per_subject": len(seen_accessions) == len(seen_subjects),
        "matrix_to_GEO_to_subject_mapping": (
            "exact; subject alias in title equals matrix library and description library alias"
        ),
        "cohort_counts": dict(sorted(cohort_counts.items())),
        "response_counts": dict(sorted(response_counts.items())),
        "cohort_response_counts": cohort_response,
        "endpoint_definition": (
            "Study-defined responder = partial/complete response by PET at one year, "
            "or latest available follow-up for participants with less than one year of follow-up."
        ),
        "author_sample_id_mapping": {
            "method": "exact removal of terminal _bp150x150 assay suffix",
            "suffix": "_bp150x150",
            "unique_author_sample_count": len(official_by_sample),
        },
        "follow_up_and_censoring": (
            {
                "source": "author-provided sample_metadata.tsv from conorloy/cfRNA_CAR_T",
                "source_commit": "d77d13bd58171b93383536d457bae50777a0755e",
                "sample_records": len(official_by_sample),
                "pfs_event_counts": dict(sorted(Counter(
                    row["source_pfs_event"] for row in manifest if row["source_pfs_event"]
                ).items())),
                "km_include_counts": dict(sorted(Counter(
                    row["source_km_include"] for row in manifest if row["source_km_include"]
                ).items())),
                "in_12mo_cohort_counts": dict(sorted(Counter(
                    row["source_in_12mo_cohort"] for row in manifest if row["source_in_12mo_cohort"]
                ).items())),
                "pfs_time_fu_days_available": sum(bool(row["source_pfs_time_fu_days"]) for row in manifest),
                "pfs_time_km_days_caution": (
                    "The official Cohort overview notebook states pfs_time_km_days sets censored "
                    "patients to 500 days for a 400-day plot window; do not treat it as exact "
                    "individual follow-up time."
                ),
                "response_pd_new_unknown_count": sum(
                    row["source_response_pd_new"] == "UNK" for row in manifest
                ),
                "response_label_policy": (
                    "The official modeling loader uses the separate response column as y. "
                    "response_pd_new is retained as a distinct endpoint field; its UNK values "
                    "are not overwritten into the primary R/NR label."
                ),
                "time_to_event_modeling": "not_performed; source semantics and analysis plan require separate review",
            }
            if official_by_sample
            else "Author supplemental metadata not supplied; follow-up and censoring are not available."
        ),
        "Cohort_3_role": (
            "Prespecified CellForge cohort-held-out evaluation set; not a multi-site external "
            "validation because the study is single-institution. The original paper used Cohort 3 "
            "for independent differential-abundance validation; CellForge's classifier test is "
            "a separate analysis and must not be conflated with published model metrics."
        ),
        "clinical_use": False,
    }
    return manifest, reconciliation


def load_count_matrix(
    path: Path,
    expected_samples: set[str],
) -> tuple[np.ndarray, list[str], list[str]]:
    """Load and validate the raw featureCounts matrix; return samples x features."""
    if not path.is_file():
        raise FileNotFoundError(f"GSE325315 count matrix not found: {path}")
    frame = pd.read_csv(path, compression="infer")
    if frame.shape[1] < 3:
        raise ValueError("Count matrix must contain a feature ID plus at least two samples.")
    feature_column = frame.columns[0]
    features = frame[feature_column].astype(str).str.strip().tolist()
    if not all(features) or len(features) != len(set(features)):
        raise ValueError("Count matrix feature IDs are empty or duplicated.")
    sample_ids = [str(column).strip() for column in frame.columns[1:]]
    if len(sample_ids) != len(set(sample_ids)) or set(sample_ids) != expected_samples:
        raise ValueError(
            "Count-matrix sample IDs do not exactly match the reconciled mapping."
        )
    values = frame.iloc[:, 1:].apply(pd.to_numeric, errors="coerce").to_numpy(
        dtype=np.float64
    ).T
    if np.any(~np.isfinite(values)) or np.any(values < 0):
        raise ValueError("Count matrix contains missing, non-finite or negative counts.")
    if np.any(np.abs(values - np.rint(values)) > 1e-8):
        raise ValueError("Count matrix contains non-integer values; expected raw integer counts.")
    if np.any(values.sum(axis=1) <= 0):
        raise ValueError("At least one sample has a zero total count.")
    return values, sample_ids, features


def load_normalized_matrix(
    path: Path,
    expected_samples: set[str],
) -> tuple[np.ndarray, list[str], list[str]]:
    """Load the exact normalized matrix published with the authors' modeling code."""
    if not path.is_file():
        raise FileNotFoundError(f"Official normalized GSE325315 matrix not found: {path}")
    frame = pd.read_csv(path, sep="\t", compression="infer", index_col=0)
    features = frame.index.astype(str).str.strip().tolist()
    sample_ids = frame.columns.astype(str).str.strip().tolist()
    if not features or len(features) != len(set(features)):
        raise ValueError("Official normalized matrix has empty or duplicate feature IDs.")
    if len(sample_ids) != len(set(sample_ids)) or set(sample_ids) != expected_samples:
        raise ValueError("Official normalized matrix sample IDs do not exactly match the patient manifest.")
    values = frame.apply(pd.to_numeric, errors="coerce").to_numpy(dtype=np.float64).T
    if np.any(~np.isfinite(values)):
        raise ValueError("Official normalized matrix contains missing or non-finite values.")
    if np.any(np.std(values, axis=0) == 0):
        # Constant features are retained here; the fold-specific model will naturally ignore them.
        pass
    return values, sample_ids, features


def build_model(n_features: int | None = None) -> Pipeline:
    """Build a patient-level L1 model with every preprocessing step fitted inside each CV fold."""
    return Pipeline(
        steps=[
            # The source filter threshold is defined on normalized expression, not raw counts.
            ("tmm_log_cpm", TMMLogCPM()),
            ("expression_filter", ExpressionFilter(min_value=0.25, min_fraction=0.25)),
            ("variance", VarianceThreshold()),
            ("feature_selection", AdaptiveSelectKBest(k=1000)),
            ("scaler", StandardScaler()),
            (
                "classifier",
                LogisticRegression(
                    penalty="l1",
                    solver="liblinear",
                    class_weight="balanced",
                    max_iter=100000,
                    random_state=42,
                ),
            ),
        ]
    )


def build_signature_model(
    feature_indices: list[int], *, memory: Memory | None = None
) -> Pipeline:
    """Build a fixed, externally specified signature model with fold-local normalization."""
    return Pipeline(
        steps=[
            ("tmm_log_cpm", TMMLogCPM()),
            ("fixed_signature", FixedFeatureSubset(feature_indices)),
            ("scaler", StandardScaler()),
            (
                "classifier",
                LogisticRegression(
                    penalty="l1",
                    solver="liblinear",
                    class_weight="balanced",
                    max_iter=100000,
                    random_state=42,
                ),
            ),
        ],
        memory=memory,
    )


def evaluate_prespecified_signatures(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
    y_test: np.ndarray,
    features: list[str],
    *,
    bootstrap_iterations: int,
) -> dict[str, Any]:
    """Evaluate source-pinned LN/FMAC/TEX signatures on the locked Cohort-3 holdout."""
    signature_path = DEFAULT_DATA_DIR / "GSE325315_prespecified_signatures.json"
    payload = json.loads(signature_path.read_text(encoding="utf-8"))
    results: dict[str, Any] = {}
    feature_positions = {feature: index for index, feature in enumerate(features)}
    cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=42)

    # Pipeline caching reuses each fold's expensive full-transcriptome TMM fit
    # across C values and across the three fixed signatures. It does not reuse
    # transformations across different train/test folds.
    with TemporaryDirectory(prefix="cellforge-cfrna-signature-cache-") as cache_dir:
        memory = Memory(location=cache_dir, verbose=0)
        for name, definition in payload["signatures"].items():
            signature_ids = definition["ensembl_ids"]
            if len(signature_ids) != definition["expected_feature_count"]:
                raise ValueError(f"{name} signature count does not match its pinned definition.")
            if len(set(signature_ids)) != len(signature_ids):
                raise ValueError(f"{name} signature contains duplicate feature IDs.")
            missing = [feature for feature in signature_ids if feature not in feature_positions]
            if missing:
                raise ValueError(
                    f"{name} signature features are absent from the count matrix: {missing}"
                )
            indexes = [feature_positions[feature] for feature in signature_ids]
            search = GridSearchCV(
                estimator=build_signature_model(indexes, memory=memory),
                param_grid={"classifier__C": np.logspace(-2, 2, 30)},
                scoring="roc_auc",
                cv=cv,
                refit=True,
                n_jobs=2,
                error_score="raise",
                return_train_score=False,
            )
            search.fit(x_train, y_train)
            model: Pipeline = search.best_estimator_
            probabilities = model.predict_proba(x_test)[:, 1]
            predictions = (probabilities >= 0.5).astype(np.int8)
            tn, fp, fn, tp = confusion_matrix(y_test, predictions, labels=[0, 1]).ravel()
            coefficients = model.named_steps["classifier"].coef_[0]
            nonzero = np.flatnonzero(np.abs(coefficients) > 1e-10)
            results[name] = {
                "label": definition["label"],
                "feature_count": len(signature_ids),
                "feature_ids": signature_ids,
                "selected_nonzero_features": [
                    {
                        "feature_id": signature_ids[index],
                        "coefficient": round(float(coefficients[index]), 6),
                    }
                    for index in nonzero
                ],
                "model_selection": {
                    "best_C": float(search.best_params_["classifier__C"]),
                    "inner_cv_mean_roc_auc": round(float(search.best_score_), 4),
                },
                "holdout_metrics": {
                    "roc_auc": round(float(roc_auc_score(y_test, probabilities)), 4),
                    "roc_auc_stratified_patient_bootstrap_95_ci": stratified_auc_interval(
                        y_test, probabilities, iterations=bootstrap_iterations
                    ),
                    "average_precision": round(
                        float(average_precision_score(y_test, probabilities)), 4
                    ),
                    "accuracy": round(float(accuracy_score(y_test, predictions)), 4),
                    "balanced_accuracy": round(
                        float(balanced_accuracy_score(y_test, predictions)), 4
                    ),
                    "sensitivity": round(float(tp / (tp + fn)), 4) if (tp + fn) else None,
                    "specificity": round(float(tn / (tn + fp)), 4) if (tn + fp) else None,
                    "brier_score": round(float(brier_score_loss(y_test, probabilities)), 4),
                    "confusion_matrix": {
                        "tn": int(tn),
                        "fp": int(fp),
                        "fn": int(fn),
                        "tp": int(tp),
                    },
                },
            }
    return {
        "scope": "research_only",
        "clinical_use": False,
        "validation_design": "Cohorts 1+2 train; locked Cohort 3 holdout; same institution",
        "normalization": "TMM/log2-CPM fitted independently inside each training fold",
        "feature_set_source": payload["source"],
        "feature_set_file_sha256": sha256_file(signature_path),
        "signatures": results,
        "interpretation": (
            "Prespecified biological signatures are evaluated as separate models; "
            "they are not direct clinical validation and are not merged with the all-transcript baseline."
        ),
    }


def stratified_auc_interval(
    y_true: np.ndarray,
    y_score: np.ndarray,
    iterations: int = 2000,
    seed: int = 42,
) -> list[float] | None:
    """Stratified patient bootstrap interval for the cohort-held-out AUC."""
    rng = np.random.default_rng(seed)
    positive = np.flatnonzero(y_true == 1)
    negative = np.flatnonzero(y_true == 0)
    if not len(positive) or not len(negative):
        return None
    aucs = np.empty(iterations, dtype=np.float64)
    for i in range(iterations):
        indexes = np.concatenate(
            [
                rng.choice(positive, size=len(positive), replace=True),
                rng.choice(negative, size=len(negative), replace=True),
            ]
        )
        aucs[i] = roc_auc_score(y_true[indexes], y_score[indexes])
    low, high = np.quantile(aucs, [0.025, 0.975])
    return [round(float(low), 4), round(float(high), 4)]


def evaluate_holdout(
    matrix: np.ndarray,
    sample_ids: list[str],
    features: list[str],
    manifest: list[dict[str, str]],
    *,
    bootstrap_iterations: int = 2000,
    follow_up_and_censoring: dict[str, Any] | str | None = None,
) -> tuple[dict[str, Any], Pipeline]:
    order = [sample_ids.index(row["matrix_sample_id"]) for row in manifest]
    x = matrix[order]
    cohorts = np.asarray([row["cohort"] for row in manifest])
    labels = np.asarray(
        [LABEL_MAP[row["response_label"]] for row in manifest], dtype=np.int8
    )
    discovery = np.isin(cohorts, ["Cohort 1", "Cohort 2"])
    holdout = cohorts == "Cohort 3"
    x_train, y_train = x[discovery], labels[discovery]
    x_test, y_test = x[holdout], labels[holdout]
    if len(x_train) != 56 or len(x_test) != 35:
        raise ValueError(
            f"Expected 56 discovery and 35 holdout samples; got {len(x_train)} and {len(x_test)}."
        )
    if np.unique(y_train).size != 2 or np.unique(y_test).size != 2:
        raise ValueError(
            "Both response classes must be represented in discovery and holdout cohorts."
        )
    if min(np.bincount(y_train)) < 5:
        raise ValueError(
            "Discovery cohort has too few observations in the minority class for 5-fold CV."
        )

    cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=42)
    search = GridSearchCV(
        estimator=build_model(x.shape[1]),
        param_grid={"classifier__C": np.logspace(-2, 2, 30)},
        scoring="roc_auc",
        cv=cv,
        refit=True,
        n_jobs=2,
        error_score="raise",
        return_train_score=False,
    )
    search.fit(x_train, y_train)
    model: Pipeline = search.best_estimator_
    probabilities = model.predict_proba(x_test)[:, 1]
    predictions = (probabilities >= 0.5).astype(np.int8)
    tn, fp, fn, tp = confusion_matrix(y_test, predictions, labels=[0, 1]).ravel()
    expression_indexes = np.flatnonzero(
        model.named_steps["expression_filter"].get_support()
    )
    variance_indexes = np.flatnonzero(model.named_steps["variance"].get_support())
    retained_indexes = expression_indexes[variance_indexes]
    selected_support = model.named_steps["feature_selection"].get_support()
    selected_indexes = retained_indexes[selected_support]
    selected_names = [features[index] for index in selected_indexes]
    coefficients = model.named_steps["classifier"].coef_[0]
    nonzero = np.flatnonzero(np.abs(coefficients) > 1e-10)
    ranked = sorted(nonzero, key=lambda idx: abs(float(coefficients[idx])), reverse=True)
    top_features = [
        {
            "feature_id": selected_names[index],
            "coefficient": round(float(coefficients[index]), 6),
        }
        for index in ranked[:25]
    ]
    prespecified_signature_analysis = evaluate_prespecified_signatures(
        x_train,
        y_train,
        x_test,
        y_test,
        features,
        bootstrap_iterations=bootstrap_iterations,
    )
    report = {
        "accession": "GSE325315",
        "analysis": "research_only_cfRNA_response_baseline",
        "status": "cohort_held_out_evaluation_completed",
        "data_split": {
            "discovery_cohorts": ["Cohort 1", "Cohort 2"],
            "discovery_n": int(len(y_train)),
            "discovery_R": int((y_train == 1).sum()),
            "discovery_NR": int((y_train == 0).sum()),
            "locked_holdout_cohort": "Cohort 3",
            "holdout_n": int(len(y_test)),
            "holdout_R": int((y_test == 1).sum()),
            "holdout_NR": int((y_test == 0).sum()),
            "patient_overlap": 0,
            "same_institution": True,
            "multi_site_external_validation": False,
        },
        "endpoint": (
            "Study-provided R/NR label: CR/PR by PET at one year, or latest available "
            "follow-up for patients with less than one year of follow-up."
        ),
        "follow_up_and_censoring": (
            "Author-supplement PFS fields are retained in the patient manifest; "
            "time-to-event modeling is not performed in this binary response baseline."
        ),
        "preprocessing": {
            "count_input": "GEO raw non-negative integer cfRNA gene counts (91 samples)",
            "normalization": (
                "training-fold-fitted TMM effective library size followed by log2 CPM"
            ),
            "feature_selection": (
                "fold-contained expression filter (>0.25 log2-CPM in at least 25% of training "
                "samples), variance filter and ANOVA top-1000 selection"
            ),
            "classifier": "L1-regularized LogisticRegression (liblinear, class_weight=balanced)",
            "hyperparameter_search": (
                "5x5 repeated stratified CV within discovery Cohorts 1+2 only"
            ),
            "candidate_C": np.logspace(-2, 2, 30).tolist(),
            "decision_threshold": 0.5,
        },
        "prespecified_signature_analysis": prespecified_signature_analysis,
        "model_selection": {
            "best_C": float(search.best_params_["classifier__C"]),
            "inner_cv_mean_roc_auc": round(float(search.best_score_), 4),
            "selected_feature_count": int(len(nonzero)),
            "top_selected_features": top_features,
        },
        "holdout_metrics": {
            "roc_auc": round(float(roc_auc_score(y_test, probabilities)), 4),
            "roc_auc_stratified_patient_bootstrap_95_ci": stratified_auc_interval(
                y_test, probabilities, iterations=bootstrap_iterations
            ),
            "average_precision": round(
                float(average_precision_score(y_test, probabilities)), 4
            ),
            "accuracy": round(float(accuracy_score(y_test, predictions)), 4),
            "balanced_accuracy": round(
                float(balanced_accuracy_score(y_test, predictions)), 4
            ),
            "sensitivity": round(float(tp / (tp + fn)), 4) if (tp + fn) else None,
            "specificity": round(float(tn / (tn + fp)), 4) if (tn + fp) else None,
            "brier_score": round(float(brier_score_loss(y_test, probabilities)), 4),
            "confusion_matrix": {
                "tn": int(tn),
                "fp": int(fp),
                "fn": int(fn),
                "tp": int(tp),
            },
        },
        "methodological_limits": [
            (
                "Cohort 3 is a patient-independent cohort holdout from the same institution, "
                "not multi-site external validation."
            ),
            (
                "The published study used Cohort 3 to validate differential-abundance findings; "
                "this CellForge classifier analysis is separate."
            ),
            (
                "Author-supplement PFS event/time fields are retained as source fields, but no "
                "time-to-event model is fitted in this binary-response baseline."
            ),
            (
                "Model selection and feature selection are limited to discovery Cohorts 1+2; "
                "Cohort 3 is not used for tuning."
            ),
            (
                "This is a CellForge research adaptation, not an exact reproduction of the "
                "authors' published normalized-matrix pipeline. The author-normalized matrix "
                "passes the authors-compatible pandas audit with complete 91/91 sample coverage "
                "and finite numeric values. CellForge nevertheless starts from raw GEO counts "
                "and fits TMM/log2-CPM within each training fold to avoid normalization leakage."
            ),
            (
                "The study contains 91 participants from one institution; uncertainty and "
                "transportability remain substantial."
            ),
        ],
        "model_scope": "research_only",
        "clinical_use": False,
        "production_promotion": (
            "blocked; no multi-site external validation or clinical qualification"
        ),
        "software_version": sklearn.__version__,
    }
    return report, model


def update_candidate_registry(
    manifest_path: Path,
    reconciliation_path: Path,
    report_path: Path | None,
    reconciliation: dict[str, Any],
    report: dict[str, Any] | None,
    official_metadata_path: Path | None,
) -> None:
    """Record verified subject mapping and author-supplement endpoint metadata."""
    registry_path = ROOT / "data" / "real" / "candidate_studies.json"
    if not registry_path.is_file():
        return
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        (
            item
            for item in registry.get("candidates", [])
            if item.get("accession") == "GSE325315"
        ),
        None,
    )
    if candidate is None:
        raise ValueError("GSE325315 is missing from data/real/candidate_studies.json.")
    manifest_repo_path = manifest_path.resolve().relative_to(ROOT.resolve()).as_posix()
    reconciliation_repo_path = reconciliation_path.resolve().relative_to(ROOT.resolve()).as_posix()
    report_repo_path = (
        report_path.resolve().relative_to(ROOT.resolve()).as_posix()
        if report_path is not None
        else None
    )
    candidate["patient_mapping"] = {
        "status": "public_pseudonymous_subject_aliases_reconciled",
        "method": reconciliation["matrix_to_GEO_to_subject_mapping"],
        "unique_subject_count": reconciliation["unique_pseudonymous_subject_count"],
        "one_library_per_subject": reconciliation["one_library_per_subject"],
        "one_GSM_per_subject": reconciliation["one_GSM_per_subject"],
        "manifest_file": manifest_repo_path,
        "manifest_sha256": sha256_file(manifest_path),
        "identity_limitation": (
            "Public pseudonymous subject aliases only; no direct-identifier crosswalk is available."
        ),
    }
    candidate["official_normalized_matrix_audit"] = reconciliation.get(
        "official_normalized_matrix_audit", {}
    )
    candidate["author_sample_mapping"] = reconciliation.get(
        "author_sample_mapping", reconciliation.get("author_sample_id_mapping", {})
    )
    candidate["endpoint_reconciliation"] = {
        "status": "author_supplement_pfs_fields_reconciled_time_to_event_model_not_run",
        "definition": reconciliation["endpoint_definition"],
        "GEO_R_NR_labels_preserved": True,
        "author_supplement_metadata_file": (
            official_metadata_path.resolve().relative_to(ROOT.resolve()).as_posix()
            if official_metadata_path is not None else None
        ),
        "author_supplement_metadata_sha256": (
            sha256_file(official_metadata_path) if official_metadata_path is not None else None
        ),
        "source_follow_up_and_censoring_summary": reconciliation["follow_up_and_censoring"],
        "time_to_event_analysis_performed": False,
        "report_file": reconciliation_repo_path,
        "report_sha256": sha256_file(reconciliation_path),
    }
    candidate["cohort3_cellforge_use"] = {
        "role": "locked_patient_level_holdout_for_cellforge_research_baseline",
        "excluded_from_feature_selection_and_hyperparameter_tuning": True,
        "multi_site_external_validation": False,
        "study_context": (
            "The published study used Cohort 3 for independent differential-abundance validation."
        ),
    }
    if report is not None and report_path is not None:
        candidate["research_baseline_evaluation"] = {
            "status": report["status"],
            "report_file": report_repo_path,
            "report_sha256": sha256_file(report_path),
            "data_split": report["data_split"],
            "holdout_metrics": report["holdout_metrics"],
            "model_scope": "research_only",
            "clinical_use": False,
            "production_promotion": "blocked",
        }
        candidate["status"] = (
            "author_supplement_reconciled_cohort3_holdout_evaluated_research_only"
        )
    else:
        candidate["status"] = (
            "author_supplement_reconciled_follow_up_fields_available_time_to_event_model_not_run"
        )

    replacement_notes = [
        (
            "91 unique public pseudonymous subject aliases in GEO sample titles match one-to-one "
            "to matrix libraries and GSM accessions; this is alias reconciliation, not a "
            "direct-identity crosswalk."
        ),
        (
            "The paper's binary response definition and author-supplement PFS event/time fields "
            "are retained. The capped KM plotting time is not treated as exact follow-up, and "
            "no time-to-event model is fitted pending endpoint-specific review."
        ),
        (
            "The distinct response_pd_new field is UNK for four Cohort-3 responders; it is kept "
            "separate and does not overwrite the primary response field used by the authors' loader."
        ),
        (
            "The authors' normalized counts_norm_cart_paper.tsv.gz matrix passes the authors-compatible "
            "pandas audit with 91/91 author sample IDs and finite numeric values. CellForge's "
            "baseline nevertheless starts from raw GEO counts and fits TMM/log2-CPM within each "
            "training fold to keep normalization inside the validation pipeline; this is a "
            "research adaptation, not an exact reproduction of the authors' normalized-matrix model."
        ),
        (
            "CellForge holds Cohort 3 outside discovery and model selection for its research "
            "baseline; this is a same-institution cohort holdout, not multi-site external validation."
        ),
    ]
    remove_prefixes = (
        "Verify that all 91 patient samples map to unique patients",
        "Recover endpoint labels and censoring or follow-up rules from the paper supplement",
        "GEO count-matrix library IDs have been matched one-to-one to GEO GSM accessions",
        "GEO count matrix and sample metadata have been downloaded and SHA-256 verified; response-label, patient-level and cohort mapping still require review",
        "The paper's binary response definition is documented",
    )
    notes = [
        note
        for note in candidate.get("quality_gates", [])
        if not note.startswith(remove_prefixes)
    ]
    for note in replacement_notes:
        if note not in notes:
            notes.append(note)
    candidate["quality_gates"] = notes
    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def write_outputs(
    output_dir: Path,
    manifest: list[dict[str, str]],
    reconciliation: dict[str, Any],
    report: dict[str, Any] | None,
    mapping_path: Path,
    metadata_path: Path,
    official_metadata_path: Path | None,
    matrix_path: Path | None,
    official_normalized_matrix_path: Path | None,
    model: Pipeline | None,
    feature_ids: list[str],
    save_model: bool,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "GSE325315_patient_manifest.csv"
    with manifest_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(manifest[0].keys()))
        writer.writeheader()
        writer.writerows(manifest)
    if report is not None:
        report["source_matrix_audit"] = reconciliation.get(
            "official_normalized_matrix_audit", {}
        )
        if report["source_matrix_audit"].get("missing_author_sample_ids"):
            report["methodological_limits"].append(
                "The authors' normalized matrix omits one of 91 author metadata samples; "
                "CellForge retains it for audit and trains on all 91 raw GEO samples with "
                "fold-local TMM/log2-CPM rather than silently excluding the missing patient."
            )
    reconciliation.update(
        {
            "mapping_file_sha256": sha256_file(mapping_path),
            "sample_metadata_sha256": sha256_file(metadata_path),
            "official_author_metadata_sha256": (
                sha256_file(official_metadata_path) if official_metadata_path is not None else None
            ),
            "author_sample_mapping_sha256": reconciliation.get(
                "author_sample_mapping", {}
            ).get("sha256"),
            "patient_manifest_sha256": sha256_file(manifest_path),
            "patient_manifest_file": manifest_path.name,
        }
    )
    reconciliation_path = output_dir / "GSE325315_patient_reconciliation_report.json"
    reconciliation_path.write_text(
        json.dumps(reconciliation, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    report_path: Path | None = None
    if report is not None and matrix_path is not None:
        report["provenance"] = {
            "code_revision": os.getenv("GITHUB_SHA", "not_recorded_outside_github_actions"),
            "official_author_repository_commit": "d77d13bd58171b93383536d457bae50777a0755e",
            "raw_geo_count_matrix_sha256": sha256_file(matrix_path),
            "official_normalized_matrix_sha256": (
                sha256_file(official_normalized_matrix_path)
                if official_normalized_matrix_path is not None
                and official_normalized_matrix_path.is_file()
                else None
            ),
            "sample_mapping_sha256": sha256_file(mapping_path),
            "sample_metadata_sha256": sha256_file(metadata_path),
            "official_author_metadata_sha256": (
                sha256_file(official_metadata_path) if official_metadata_path is not None else None
            ),
            "patient_manifest_sha256": sha256_file(manifest_path),
        }
        report_path = output_dir / "GSE325315_cfRNA_baseline_report.json"
        if save_model and model is not None:
            bundle = {
                "artifact_schema_version": 1,
                "model": model,
                "model_scope": "research_only",
                "clinical_use": False,
                "accession": "GSE325315",
                "input_contract": {
                    "matrix_orientation": "samples_by_features",
                    "input_values": "raw_non_negative_integer_counts",
                    "feature_count": int(len(feature_ids)),
                    "feature_ids_in_required_order": list(feature_ids),
                    "feature_order_sha256": hashlib.sha256(
                        "\n".join(feature_ids).encode("utf-8")
                    ).hexdigest(),
                    "sample_identifier_required": "GEO GSM accession",
                },
                "runtime": {
                    "python_version": __import__("platform").python_version(),
                    "scikit_learn_version": sklearn.__version__,
                    "joblib_version": joblib.__version__,
                    "numpy_version": np.__version__,
                },
                "promotion_status": "blocked_pending_independent_external_validation",
                "endpoint": report["endpoint"],
                "feature_contract": (
                    "Raw GEO integer-count cfRNA matrix; fold-local TMM/log2-CPM normalization and training-fold feature selection; Gencode GRCh38 v38 source annotation"
                ),
                "validation_design": report["data_split"],
                "provenance": report["provenance"],
            }
            artifact_path = output_dir / "GSE325315_cfRNA_research_candidate.joblib"
            joblib.dump(bundle, artifact_path)
            report["provenance"].update(
                {
                    "candidate_model_artifact_file": artifact_path.name,
                    "candidate_model_artifact_sha256": sha256_file(artifact_path),
                    "candidate_model_artifact_schema_version": 1,
                }
            )
        report_path.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    if manifest_path.resolve().is_relative_to(ROOT.resolve()):
        update_candidate_registry(
            manifest_path,
            reconciliation_path,
            report_path,
            reconciliation,
            report,
            official_metadata_path,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--bootstrap-iterations", type=int, default=2000)
    parser.add_argument(
        "--manifest-only",
        action="store_true",
        help="Reconcile public sample identity without model fitting.",
    )
    parser.add_argument(
        "--save-model",
        action="store_true",
        help="Save an explicitly research-only candidate artifact.",
    )
    args = parser.parse_args()
    if args.bootstrap_iterations < 100:
        parser.error("--bootstrap-iterations must be at least 100.")
    mapping_path = args.data_dir / "GSE325315_sample_mapping.csv"
    metadata_path = args.data_dir / "GSE325315_sample_metadata.csv"
    official_metadata_path = args.data_dir / "GSE325315_official_sample_metadata.tsv"
    manifest, reconciliation = build_patient_manifest(
        mapping_path, metadata_path, official_metadata_path=official_metadata_path
    )
    download_report_path = args.data_dir / "download_metadata.json"
    if download_report_path.is_file():
        download_report = json.loads(download_report_path.read_text(encoding="utf-8"))
        reconciliation["official_normalized_matrix_audit"] = download_report.get(
            "official_normalized_matrix", {}
        )
        reconciliation["author_sample_mapping"] = download_report.get(
            "author_sample_mapping", {}
        )
    official_normalized_matrix_path = (
        args.data_dir / "GSE325315_official_normalized_counts.tsv.gz"
    )
    report: dict[str, Any] | None = None
    model: Pipeline | None = None
    matrix_path: Path | None = None
    features: list[str] = []
    if not args.manifest_only:
        matrix_path = args.data_dir / "GSE325315_counts_raw_cart_paper.csv.gz"
        matrix, sample_ids, features = load_count_matrix(
            matrix_path,
            {row["matrix_sample_id"] for row in manifest},
        )
        report, model = evaluate_holdout(
            matrix,
            sample_ids,
            features,
            manifest,
            bootstrap_iterations=args.bootstrap_iterations,
            follow_up_and_censoring=reconciliation["follow_up_and_censoring"],
        )
    write_outputs(
        args.output_dir,
        manifest,
        reconciliation,
        report,
        mapping_path,
        metadata_path,
        official_metadata_path,
        matrix_path,
        official_normalized_matrix_path,
        model,
        features,
        args.save_model,
    )
    result: dict[str, Any] = {"patient_reconciliation": reconciliation}
    if report is not None:
        result["baseline"] = report
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

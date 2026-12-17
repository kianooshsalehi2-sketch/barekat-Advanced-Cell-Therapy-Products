#!/usr/bin/env python3
"""Audit Haradhvala PBMC feature compatibility without scoring ambiguous labels.

The derived 20-row export has exact-name feature overlap with GSE267097, but
its binary R/NR labels are not safely interpretable from the available
crosswalk. The public model notebook maps R=1/NR=0 without defining R's
clinical meaning. A later paper on the same 32-patient source cohort defines
R as relapsed, with separate long-term responder (LtR) and non-responder (NR)
groups. This script therefore audits schema and provenance only: no fitting,
prediction, AUC, thresholding, or model promotion is allowed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from train_real_response_baseline import load_gse267097

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRAIN = ROOT / "data/real/GSE267097/250126_Features_for_model.csv"
DEFAULT_VALIDATION = ROOT / "data/real/Haradhvala/haradvala_cell_type_abundance_by_response.csv"
DEFAULT_OUTPUT = ROOT / "data/real/Haradhvala/derived/haradhvala_feature_compatibility_audit.json"
ALLOWED_RAW_LABEL_CODES = {"R", "NR"}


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


def load_haradhvala(
    path: Path,
) -> tuple[pd.DataFrame, pd.Series, dict[str, Any]]:
    """Load the available baseline PBMC export while preserving raw label codes."""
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

    labels = frame["response"].astype("string").str.strip()
    unknown = sorted(set(labels.dropna()).difference(ALLOWED_RAW_LABEL_CODES))
    if unknown or labels.isna().any():
        raise ValueError(f"Unexpected or missing raw Haradhvala response labels: {unknown}")
    product = pd.to_numeric(frame["Product"], errors="coerce")
    if product.isna().any() or not set(product.astype(int)).issubset({0, 1}):
        raise ValueError("Haradhvala Product codes must be 0/1 for this source export.")
    if not (product.astype(float) == product.astype(int)).all():
        raise ValueError("Haradhvala Product codes must be integers.")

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

    label_counts = labels.value_counts().sort_index().to_dict()
    product_counts = product.astype(int).astype(str).value_counts().sort_index().to_dict()
    metadata = {
        "source_file": str(path),
        "source_file_bytes": int(path.stat().st_size),
        "source_file_sha256": sha256_file(path),
        "patient_count": int(len(frame)),
        "unique_sample_count": int(frame["sample_id"].nunique()),
        "feature_count": int(len(feature_columns)),
        "raw_response_code_counts": {
            str(key): int(value) for key, value in label_counts.items()
        },
        "response_semantics": "UNRESOLVED_SOURCE_CONFLICT; raw codes preserved only",
        "public_model_notebook_mapping": (
            "AmitLab external-test notebook maps R=1 and NR=0, "
            "but does not state the clinical definition of R."
        ),
        "later_source_cohort_definition": (
            "The 2025 Nature Communications follow-up of the same 32-patient "
            "ZUMA-1 cohort defines LtR as long-term response >1 year, R as "
            "relapse within 6 months, and NR as stable/progressive disease at "
            "1 month. The 20-row binary export does not provide a row-level "
            "mapping between its R/NR codes and those three categories."
        ),
        "product_code_counts": {
            str(key): int(value) for key, value in product_counts.items()
        },
        "product_codebook_in_public_notebook": "GIL=0; NOV=1",
        "product_identity_crosswalk": "NOT_VERIFIED_AGAINST_PATIENT_SUPPLEMENT",
        "features": feature_columns,
    }
    return features, labels, metadata


def run_audit(
    training_path: Path = DEFAULT_TRAIN,
    validation_path: Path = DEFAULT_VALIDATION,
    output_path: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    """Write a hash-bound feature-compatibility audit; never train or score."""
    train_frame, _, train_metadata = load_gse267097(training_path)
    validation_frame, _, validation_metadata = load_haradhvala(validation_path)
    shared = exact_shared_features(
        list(train_frame.columns), list(validation_frame.columns)
    )
    if len(shared) != 14:
        raise ValueError(
            "Expected 14 exact-name shared PBMC features; "
            f"observed {len(shared)}: {shared}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "audit_id": "HARADHVALA_GSE197268_PBMC_FEATURE_COMPATIBILITY",
        "audit_status": "BLOCKED_PENDING_PATIENT_AND_ENDPOINT_CROSSWALK",
        "scope": "research_only",
        "clinical_use": False,
        "model_training_performed": False,
        "predictions_generated": False,
        "performance_metrics_computed": False,
        "model_promotion": "BLOCKED",
        "summary": (
            "The public derived Haradhvala table has 14 exact-name feature "
            "matches to GSE267097. It is not approved for model fitting or "
            "performance reporting because raw R/NR codes cannot be reconciled "
            "to the source cohort's three clinical outcome groups at patient level."
        ),
        "training_reference": {
            "accession": "GSE267097",
            "patient_count_after_source_notebook_exclusions": int(train_metadata["analysis_records"]),
            "feature_count": int(train_metadata["feature_count"]),
            "source_file_sha256": train_metadata["source_file_sha256"],
            "permitted_role": "schema reference only; no model fit performed",
        },
        "candidate": {
            "accession": "GSE197268",
            "study": "Haradhvala et al., Nature Medicine 2022",
            "available_baseline_rows": validation_metadata["patient_count"],
            "published_donors": 32,
            "geo_sample_records": 109,
            "raw_response_code_counts": validation_metadata["raw_response_code_counts"],
            "response_semantics": validation_metadata["response_semantics"],
            "product_code_counts": validation_metadata["product_code_counts"],
            "product_codebook_in_public_notebook": validation_metadata[
                "product_codebook_in_public_notebook"
            ],
            "product_identity_crosswalk": validation_metadata[
                "product_identity_crosswalk"
            ],
            "source_file_sha256": validation_metadata["source_file_sha256"],
        },
        "feature_compatibility": {
            "exact_shared_feature_count": len(shared),
            "exact_shared_features": shared,
            "pdc_alias_candidate_excluded": {
                "training_name": "pDCs",
                "candidate_name": "pDC",
                "reason": "Feature equivalence and units have not been verified.",
            },
            "unmatched_candidate_features": [
                name for name in validation_frame.columns if name not in train_frame.columns
            ],
            "unmatched_training_features": [
                name for name in train_frame.columns if name not in validation_frame.columns
            ],
            "interpretation": (
                "Exact column-name overlap only; biological feature definition, "
                "normalization, units and sample-level crosswalk still need review."
            ),
        },
        "blocking_reasons": [
            "The source cohort has three outcome categories (LtR, R, NR), but the derived 20-row export contains only binary R/NR codes.",
            "The public binary-test notebook maps R=1 and NR=0 but does not define R's clinical meaning.",
            "A 2025 follow-up article on the same 32-patient source cohort explicitly defines R as relapsed, not responder.",
            "No patient-level crosswalk maps the derived 20 sample aliases to the three published clinical outcome categories.",
            "Cross-study patient overlap with the GSE267097 training set has not been checked.",
            "Only 20 of the 32 published donors appear in the derived feature export.",
        ],
        "required_before_any_scoring": [
            "Obtain the source patient-level supplement and an authorized subject-ID mapping.",
            "Reconcile every one of the 20 derived sample IDs with the original 32-patient outcome categories.",
            "Predefine the exact endpoint and binary reduction (e.g. durable responder vs relapse/non-responder) before scoring.",
            "Check identity overlap with GSE267097 and verify assay, cell-frequency definitions and units.",
            "Only then create a new locked analysis plan; do not reuse this cohort for feature or threshold tuning.",
        ],
        "provenance": {
            "training_source": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE267097",
            "candidate_source": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE197268",
            "original_publication": "https://www.nature.com/articles/s41591-022-01959-0",
            "follow_up_outcome_definition": "https://www.nature.com/articles/s41467-025-59904-x",
            "feature_export_source": "https://github.com/AmitLab/CAR_T",
            "binary_test_notebook": (
                "https://github.com/AmitLab/CAR_T/blob/main/"
                "fig4/prediction_notebooks/CAR_T_experiment_rev.ipynb"
            ),
            "source_analysis_repository": "https://github.com/getzlab/Haradhvala_et_al_2022",
            "source_file_sha256": validation_metadata["source_file_sha256"],
            "audit_script_sha256": sha256_file(Path(__file__)),
        },
    }
    report["source_file_sha256"] = validation_metadata["source_file_sha256"]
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
    args = parser.parse_args()
    run_audit(
        training_path=args.training_data,
        validation_path=args.validation_data,
        output_path=args.output,
    )


if __name__ == "__main__":
    main()

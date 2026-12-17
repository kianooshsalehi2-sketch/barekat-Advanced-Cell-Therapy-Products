#!/usr/bin/env python3
"""Reproduce exploratory, post-infusion WRS associations in JCI207142.

This is descriptive re-analysis of the article's own supporting values. It is not
independent validation, a pre-infusion predictor, or a clinical decision tool.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import rankdata, spearmanr

EXPECTED_ROWS = 41
REQUIRED_COLUMNS = {
    "study_id",
    "dataset_id",
    "source_record_index",
    "cellforge_row_key",
    "plasma_wrs_post_infusion",
    "crs_grade_source",
    "icans_grade_source",
    "clinical_use",
}


def _finite_float(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for {label}") from exc
    if not math.isfinite(number):
        raise ValueError(f"Non-finite numeric value for {label}")
    return number


def _validate_rows(rows: list[dict[str, Any]]) -> None:
    if len(rows) != EXPECTED_ROWS:
        raise ValueError(f"Expected {EXPECTED_ROWS} JCI207142 observations, got {len(rows)}")
    keys: set[str] = set()
    for index, row in enumerate(rows, start=1):
        missing = REQUIRED_COLUMNS - set(row)
        if missing:
            raise ValueError(f"Row {index} is missing columns: {sorted(missing)}")
        if row["study_id"] != "JCI207142" or row["dataset_id"] != "JCI207142-WRS":
            raise ValueError("Input contains records from an unexpected study")
        if str(row["clinical_use"]).strip().lower() not in {"false", "0", "no"}:
            raise ValueError("Clinical-use flags must remain false")
        key = str(row["cellforge_row_key"])
        if not key or key in keys:
            raise ValueError("Missing or duplicate technical row key")
        keys.add(key)
        _finite_float(row["plasma_wrs_post_infusion"], "plasma_wrs_post_infusion")
        for field in ("crs_grade_source", "icans_grade_source"):
            grade = _finite_float(row[field], field)
            if grade != int(grade) or int(grade) not in range(5):
                raise ValueError(f"{field} must be an integer in the source range 0..4")


def _spearman_value(x: np.ndarray, y: np.ndarray) -> float:
    rank_x = rankdata(x, method="average")
    rank_y = rankdata(y, method="average")
    if np.std(rank_x) == 0 or np.std(rank_y) == 0:
        return float("nan")
    return float(np.corrcoef(rank_x, rank_y)[0, 1])


def _auc_value(scores: np.ndarray, labels: np.ndarray) -> float:
    positives = int(labels.sum())
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return float("nan")
    ranks = rankdata(scores, method="average")
    rank_sum = float(ranks[labels == 1].sum())
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def _bootstrap_ci(
    x: np.ndarray,
    y: np.ndarray,
    metric,
    *,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    values: list[float] = []
    size = len(x)
    for _ in range(n_bootstrap):
        indices = rng.integers(0, size, size=size)
        value = metric(x[indices], y[indices])
        if math.isfinite(value):
            values.append(float(value))
    if len(values) < max(100, n_bootstrap // 2):
        raise ValueError("Too few valid bootstrap replicates to estimate a stable interval")
    lower, upper = np.quantile(np.asarray(values), [0.025, 0.975])
    return {
        "ci_95_percentile": [float(lower), float(upper)],
        "bootstrap_replicates_requested": n_bootstrap,
        "bootstrap_replicates_valid": len(values),
    }


def analyze_rows(
    rows: list[dict[str, Any]], *, n_bootstrap: int = 5000, seed: int = 20261217
) -> dict[str, Any]:
    if n_bootstrap < 100:
        raise ValueError("Use at least 100 bootstrap replicates")
    _validate_rows(rows)

    x = np.asarray([_finite_float(row["plasma_wrs_post_infusion"], "WRS") for row in rows])
    crs = np.asarray([int(float(row["crs_grade_source"])) for row in rows], dtype=int)
    icans = np.asarray([int(float(row["icans_grade_source"])) for row in rows], dtype=int)
    rng = np.random.default_rng(seed)

    correlations: dict[str, Any] = {}
    for endpoint, grades in (("CRS_grade", crs), ("ICANS_grade", icans)):
        rho, p_value = spearmanr(x, grades)
        interval = _bootstrap_ci(
            x, grades, _spearman_value, n_bootstrap=n_bootstrap, rng=rng
        )
        correlations[endpoint] = {
            "spearman_rho": float(rho),
            "p_value_two_sided_unadjusted": float(p_value),
            **interval,
        }

    exploratory_endpoints = {
        "CRS_grade_ge_2_exploratory": crs >= 2,
        "CRS_grade_ge_3_exploratory": crs >= 3,
        "any_ICANS_exploratory": icans > 0,
    }
    discrimination: dict[str, Any] = {}
    for endpoint, positive in exploratory_endpoints.items():
        labels = positive.astype(int)
        auc = _auc_value(x, labels)
        interval = _bootstrap_ci(
            x, labels, _auc_value, n_bootstrap=n_bootstrap, rng=rng
        )
        discrimination[endpoint] = {
            "apparent_roc_auc": float(auc),
            "positive_observations": int(labels.sum()),
            "negative_observations": int(len(labels) - labels.sum()),
            **interval,
        }

    return {
        "schema_version": 1,
        "study_id": "JCI207142",
        "dataset_id": "JCI207142-WRS",
        "status": "PASS_EXPLORATORY_ASSOCIATION_ONLY",
        "scope": "Reproduction of associations in the source publication's own 41-row supporting-values workbook",
        "source_record_count": len(rows),
        "source_data_type": "anonymous ordered supporting-value rows; publisher patient IDs and row-level crosswalk absent",
        "assay": "serial post-infusion plasma WRS; no unit conversion",
        "timepoint_boundary": "post-infusion monitoring, not a pre-infusion predictor",
        "clinical_use": False,
        "independent_validation": False,
        "model_training_or_promotion": "PROHIBITED_FROM_THIS_EXPLORATORY_REANALYSIS",
        "resampling": {
            "method": "row-level bootstrap with replacement; rows are source-ordered anonymous observations",
            "seed": seed,
            "replicates": n_bootstrap,
            "interval": "95% percentile interval",
            "caveat": (
                "No publisher patient IDs, center labels or repeated-measure crosswalk are supplied; "
                "row-level resampling cannot verify subject independence or site-wise generalization."
            ),
        },
        "grade_counts": {
            "CRS": {str(grade): int((crs == grade).sum()) for grade in range(5)},
            "ICANS": {str(grade): int((icans == grade).sum()) for grade in range(5)},
        },
        "correlations": correlations,
        "discrimination": discrimination,
        "limitations": [
            "This reanalysis uses the same supporting values that underpin the publication and is not an independent replication.",
            "Only 41 anonymous source rows are available; the ICANS-positive count is 7.",
            "No publisher-issued patient identifier, center label, product crosswalk or indication per row is available.",
            "WRS is measured after infusion; post-infusion discrimination cannot establish pre-infusion prediction.",
            "CRS cutoffs are exploratory thresholds; p-values are unadjusted for multiple comparisons.",
            "This report does not constitute a validated toxicity model, clinical alert, treatment recommendation or evidence of clinical utility.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261217)
    args = parser.parse_args()

    raw = args.input.read_bytes()
    with args.input.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    report = analyze_rows(rows, n_bootstrap=args.bootstrap, seed=args.seed)
    report["source_file"] = {
        "name": args.input.name,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "status": report["status"],
                "rows": report["source_record_count"],
                "clinical_use": False,
                "output_sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

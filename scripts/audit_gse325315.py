"""Audit the restored GSE325315 cfRNA counts and author metadata."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

DATA_DIR = Path("data/real/GSE325315")


def _read_tsv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def audit_gse325315(repo_root: str | Path = ".") -> dict[str, Any]:
    root = Path(repo_root).resolve()
    data_dir = root / DATA_DIR
    counts_path = data_dir / "counts_raw_cart_paper.tsv.gz"
    metadata_path = data_dir / "sample_metadata.tsv"
    multisource_path = data_dir / "multisource_metadata.tsv"

    for path in (counts_path, metadata_path, multisource_path):
        if not path.is_file():
            raise FileNotFoundError(f"Required GSE325315 file is missing: {path}")

    metadata = _read_tsv(metadata_path)
    sample_ids = [row["sample_id"] for row in metadata]
    if len(metadata) != 91 or len(set(sample_ids)) != 91:
        raise ValueError("Expected 91 metadata rows with unique sample_id values")

    cohorts = Counter(row["cohort"] for row in metadata)
    expected_cohorts = {"Cohort 1": 28, "Cohort 2": 28, "Cohort 3": 35}
    if dict(cohorts) != expected_cohorts:
        raise ValueError(f"Unexpected cohort counts: {dict(cohorts)}")

    responses = Counter(row["response"] for row in metadata)
    if dict(responses) != {"NR": 27, "R": 64}:
        raise ValueError(f"Unexpected primary response counts: {dict(responses)}")

    timepoints = Counter(row["timepoint"] for row in metadata)
    if dict(timepoints) != {"PRE": 63, "leuk": 28}:
        raise ValueError(f"Unexpected timepoint counts: {dict(timepoints)}")

    secondary_response = Counter(row["response_pd_new"] for row in metadata)
    if secondary_response.get("UNK", 0) != 4:
        raise ValueError("Expected four UNK values in response_pd_new")

    row_orders = [int(row["row_order_clinical"]) for row in metadata]
    if len(set(row_orders)) != 91:
        raise ValueError("row_order_clinical must be unique for all samples")

    multisource = _read_tsv(multisource_path)
    cfrna_rows = [row for row in multisource if row.get("dataset") == "cfRNA"]
    cfrna_ids = [row["sample_id"] for row in cfrna_rows]
    if len(cfrna_rows) != 91 or set(cfrna_ids) != set(sample_ids):
        raise ValueError("cfRNA subset of multisource_metadata does not match all 91 samples")

    by_id = {row["sample_id"]: row for row in metadata}
    for row in cfrna_rows:
        source_row = by_id[row["sample_id"]]
        if row.get("response") != source_row["response"]:
            raise ValueError(f"Response label mismatch for {row['sample_id']}")
        if row.get("cohort") != source_row["cohort"]:
            raise ValueError(f"Cohort mismatch for {row['sample_id']}")

    sample_set = set(sample_ids)
    gene_ids: set[str] = set()
    matrix_sample_ids: list[str] = []
    min_count: float | None = None
    max_count: float | None = None
    gene_count = 0

    with gzip.open(counts_path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, delimiter="\t")
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError("Raw counts matrix is empty") from exc

        if len(header) < 2:
            raise ValueError("Matrix needs a gene-ID column and sample columns")
        matrix_sample_ids = header[1:]
        if len(matrix_sample_ids) != 91 or len(set(matrix_sample_ids)) != 91:
            raise ValueError("Matrix must contain 91 unique sample columns")
        if set(matrix_sample_ids) != sample_set:
            missing = sorted(sample_set - set(matrix_sample_ids))[:5]
            unexpected = sorted(set(matrix_sample_ids) - sample_set)[:5]
            raise ValueError(f"Sample-ID mismatch; missing={missing}, unexpected={unexpected}")

        for line_number, row in enumerate(reader, start=2):
            if len(row) != len(header):
                raise ValueError(
                    f"Malformed matrix row {line_number}: expected {len(header)} "
                    f"columns, found {len(row)}"
                )
            gene_id = row[0]
            if not gene_id or gene_id in gene_ids:
                raise ValueError(f"Blank or duplicate gene identifier on row {line_number}")
            gene_ids.add(gene_id)
            for raw_value in row[1:]:
                try:
                    value = float(raw_value)
                except ValueError as exc:
                    raise ValueError(f"Non-numeric count on row {line_number}") from exc
                if not math.isfinite(value) or value < 0 or not value.is_integer():
                    raise ValueError(
                        f"Raw count must be finite, non-negative and integral (row {line_number})"
                    )
                min_count = value if min_count is None else min(min_count, value)
                max_count = value if max_count is None else max(max_count, value)
            gene_count += 1

    if gene_count < 50_000:
        raise ValueError(f"Unexpectedly small raw matrix: {gene_count} genes")

    return {
        "accession": "GSE325315",
        "source_commit": "d77d13bd58171b93383536d457bae50777a0755e",
        "metadata_samples": len(metadata),
        "matrix_samples": len(matrix_sample_ids),
        "gene_count": gene_count,
        "cohort_counts": dict(cohorts),
        "response_counts": dict(responses),
        "timepoint_counts": dict(timepoints),
        "response_pd_new_counts": dict(secondary_response),
        "multisource_rows": len(multisource),
        "multisource_cfrna_rows": len(cfrna_rows),
        "matrix_sample_set_matches_metadata": True,
        "matrix_count_values": "finite_non_negative_integers",
        "min_count": min_count,
        "max_count": max_count,
        "clinical_use": False,
        "multi_site_external_validation": False,
        "status": "PASS",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    try:
        report = audit_gse325315(args.repo_root)
    except (OSError, ValueError, KeyError) as exc:
        print(f"GSE325315 AUDIT FAILED: {exc}", file=sys.stderr)
        return 1

    rendered = json.dumps(report, indent=2, sort_keys=True)
    print(rendered)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
    print("GSE325315 AUDIT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

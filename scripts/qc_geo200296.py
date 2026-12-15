#!/usr/bin/env python3
"""Generate descriptive QC summaries for unnormalized GSE200296 NanoString counts.

This is an assay/data integrity report only. It does not normalize counts,
interpret CRS grades, compare clinical outcome groups, select features, or train
a model.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REQUIRED_COLUMNS = ("CodeClass", "Name", "Accession")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_attributes(path: Path | None) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    if not path.is_file():
        raise FileNotFoundError(f"RCC attributes file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "geo_accession" not in reader.fieldnames:
            raise ValueError("RCC attributes file must contain geo_accession.")
        records: dict[str, dict[str, str]] = {}
        for row in reader:
            accession = (row.get("geo_accession") or "").strip()
            if not accession:
                raise ValueError("RCC attributes contain an empty geo_accession.")
            if accession in records:
                raise ValueError(f"Duplicate GEO accession in RCC attributes: {accession}")
            records[accession] = row
        return records


def summarize_counts_matrix(
    matrix_path: Path,
    attributes_path: Path | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not matrix_path.is_file():
        raise FileNotFoundError(f"Raw counts matrix not found: {matrix_path}")

    feature_counts: Counter[str] = Counter()
    class_sample_totals: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    sample_totals: Counter[str] = Counter()
    sample_feature_counts: dict[str, Counter[str]] = defaultdict(Counter)
    feature_key_set: set[tuple[str, str, str]] = set()
    sample_ids: list[str] = []
    row_count = 0

    with gzip.open(matrix_path, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        missing = [key for key in REQUIRED_COLUMNS if key not in fields]
        if missing:
            raise ValueError(f"Raw count matrix is missing required columns: {missing}")
        sample_ids = fields[3:]
        if not sample_ids or any(not item for item in sample_ids):
            raise ValueError("Raw count matrix must contain named sample columns.")
        if len(sample_ids) != len(set(sample_ids)):
            raise ValueError("Raw count matrix contains duplicate sample IDs.")

        for line_number, row in enumerate(reader, start=2):
            row_count += 1
            code_class = (row.get("CodeClass") or "").strip()
            name = (row.get("Name") or "").strip()
            accession = (row.get("Accession") or "").strip()
            if not code_class or not name:
                raise ValueError(f"Empty CodeClass or Name in matrix row {line_number}.")
            feature_key = (code_class, name, accession)
            if feature_key in feature_key_set:
                raise ValueError(f"Duplicate feature key in matrix row {line_number}: {feature_key}")
            feature_key_set.add(feature_key)
            feature_counts[code_class] += 1

            for sample_id in sample_ids:
                raw_value = (row.get(sample_id) or "").strip()
                try:
                    value = int(raw_value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Non-integer raw count at row {line_number}, sample {sample_id}: "
                        f"{raw_value!r}"
                    ) from exc
                if value < 0:
                    raise ValueError(
                        f"Negative raw count at row {line_number}, sample {sample_id}."
                    )
                sample_totals[sample_id] += value
                class_sample_totals[code_class][sample_id] += value
                sample_feature_counts[sample_id][code_class] += 1

    if row_count == 0:
        raise ValueError("Raw counts matrix has no feature rows.")

    attributes = read_attributes(attributes_path)
    if attributes_path is not None and set(attributes) != set(sample_ids):
        missing = sorted(set(sample_ids) - set(attributes))
        extra = sorted(set(attributes) - set(sample_ids))
        raise ValueError(
            f"RCC attribute/sample IDs do not match; missing={missing}; extra={extra}"
        )
    per_sample: list[dict[str, Any]] = []
    for sample_id in sample_ids:
        attr = attributes.get(sample_id, {})
        record: dict[str, Any] = {
            "geo_accession": sample_id,
            "rcc_sample_id": attr.get("rcc_sample_id", ""),
            "total_raw_counts": sample_totals[sample_id],
            "feature_count": sum(sample_feature_counts[sample_id].values()),
        }
        for code_class in sorted(feature_counts):
            safe_key = "features_" + "_".join(
                char.lower() if char.isalnum() else "_" for char in code_class
            ).strip("_")
            record[safe_key] = sample_feature_counts[sample_id][code_class]
            record[safe_key + "_raw_count_sum"] = class_sample_totals[code_class][sample_id]
        for key in ("GeneRLF", "Date", "CartridgeID", "FovCount", "FovCounted", "BindingDensity"):
            record[key] = attr.get(key, "")
        per_sample.append(record)

    report = {
        "schema_version": 1,
        "accession": "GSE200296",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_matrix": {
            "filename": matrix_path.name,
            "bytes": matrix_path.stat().st_size,
            "sha256": sha256_file(matrix_path),
        },
        "source_rcc_attributes": (
            {
                "filename": attributes_path.name,
                "bytes": attributes_path.stat().st_size,
                "sha256": sha256_file(attributes_path),
                "records_joined": len(attributes),
            }
            if attributes_path and attributes_path.is_file()
            else None
        ),
        "sample_count": len(sample_ids),
        "feature_count": row_count,
        "code_class_feature_counts": dict(sorted(feature_counts.items())),
        "sample_count_sum_range": {
            "minimum": min(sample_totals.values()),
            "maximum": max(sample_totals.values()),
        },
        "raw_counts": True,
        "normalization": "NOT_PERFORMED",
        "clinical_labels_used": False,
        "outcome_group_comparison": "NOT_PERFORMED",
        "feature_selection": "NOT_PERFORMED",
        "model_training": "NOT_PERFORMED",
        "clinical_use": False,
        "interpretation": (
            "Descriptive assay QC only. Total counts and code-class sums are not "
            "normalization, quality thresholds, biological response evidence or "
            "clinical predictions. Review sample-level assay metrics and the "
            "manufacturer's assay-specific acceptance criteria separately."
        ),
    }
    return report, per_sample


def write_outputs(
    report: dict[str, Any],
    per_sample: list[dict[str, Any]],
    output_dir: Path,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "GSE200296_qc_report.json"
    csv_path = output_dir / "GSE200296_qc_per_sample.csv"
    if per_sample:
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(per_sample[0].keys()))
            writer.writeheader()
            writer.writerows(per_sample)
    report["per_sample_qc_file"] = {
        "filename": csv_path.name,
        "bytes": csv_path.stat().st_size if csv_path.is_file() else 0,
        "sha256": sha256_file(csv_path) if csv_path.is_file() else None,
    }
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            same_matrix = (
                previous.get("source_matrix", {}).get("sha256")
                == report.get("source_matrix", {}).get("sha256")
            )
            previous_attrs = previous.get("source_rcc_attributes") or {}
            current_attrs = report.get("source_rcc_attributes") or {}
            same_attributes = previous_attrs.get("sha256") == current_attrs.get("sha256")
            previous_timestamp = previous.get("generated_at_utc")
            if same_matrix and same_attributes and isinstance(previous_timestamp, str):
                report["generated_at_utc"] = previous_timestamp
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report_path, csv_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "real" / "GSE200296",
    )
    args = parser.parse_args()
    report, per_sample = summarize_counts_matrix(
        args.data_dir / "GSE200296_counts_matrix.csv.gz",
        args.data_dir / "GSE200296_rcc_attributes.csv",
    )
    report_path, csv_path = write_outputs(report, per_sample, args.data_dir)
    print(
        json.dumps(
            {
                "qc_report": report_path.name,
                "per_sample_qc": csv_path.name,
                "sample_count": report["sample_count"],
                "feature_count": report["feature_count"],
                "clinical_labels_used": False,
                "model_training": "NOT_PERFORMED",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

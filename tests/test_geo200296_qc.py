from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from qc_geo200296 import summarize_counts_matrix, write_outputs  # noqa: E402


def _write_matrix(path: Path, rows: list[list[str]]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["CodeClass", "Name", "Accession", "GSM0001", "GSM0002"])
        writer.writerows(rows)


def test_qc_summarizes_probe_classes_and_raw_sample_totals(tmp_path: Path) -> None:
    matrix = tmp_path / "GSE200296_counts_matrix.csv.gz"
    attributes = tmp_path / "GSE200296_rcc_attributes.csv"
    _write_matrix(
        matrix,
        [
            ["Endogenous", "CD19", "NM_001", "10", "20"],
            ["Positive", "POS_A", "", "5", "7"],
            ["Negative", "NEG_A", "", "1", "2"],
        ],
    )
    with attributes.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["geo_accession", "rcc_sample_id", "FovCount"],
        )
        writer.writeheader()
        writer.writerow(
            {"geo_accession": "GSM0001", "rcc_sample_id": "RUN-1", "FovCount": "555"}
        )
        writer.writerow(
            {"geo_accession": "GSM0002", "rcc_sample_id": "RUN-2", "FovCount": "556"}
        )

    report, per_sample = summarize_counts_matrix(matrix, attributes)

    assert report["sample_count"] == 2
    assert report["feature_count"] == 3
    assert report["code_class_feature_counts"] == {
        "Endogenous": 1,
        "Negative": 1,
        "Positive": 1,
    }
    assert report["sample_count_sum_range"] == {"minimum": 16, "maximum": 29}
    assert report["normalization"] == "NOT_PERFORMED"
    assert report["clinical_labels_used"] is False
    assert per_sample[0]["rcc_sample_id"] == "RUN-1"
    assert per_sample[0]["total_raw_counts"] == 16
    assert per_sample[1]["total_raw_counts"] == 29

    report_path, csv_path = write_outputs(report, per_sample, tmp_path)
    assert report_path.is_file()
    assert csv_path.is_file()
    assert report["per_sample_qc_file"]["filename"] == csv_path.name
    assert len(report["per_sample_qc_file"]["sha256"]) == 64


def test_qc_rejects_negative_counts(tmp_path: Path) -> None:
    matrix = tmp_path / "negative.csv.gz"
    _write_matrix(matrix, [["Endogenous", "CD19", "NM_001", "4", "-1"]])

    with pytest.raises(ValueError, match="Negative raw count"):
        summarize_counts_matrix(matrix)


def test_qc_rejects_duplicate_probe_keys(tmp_path: Path) -> None:
    matrix = tmp_path / "duplicate.csv.gz"
    _write_matrix(
        matrix,
        [
            ["Endogenous", "CD19", "NM_001", "4", "5"],
            ["Endogenous", "CD19", "NM_001", "4", "5"],
        ],
    )

    with pytest.raises(ValueError, match="Duplicate feature key"):
        summarize_counts_matrix(matrix)

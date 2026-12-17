from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import download_toxicity_metadata as intake  # noqa: E402


def test_csv_gzip_metadata_is_decompressed_and_shape_checked(tmp_path: Path) -> None:
    source = tmp_path / "source.csv.gz"
    destination = tmp_path / "source.csv"
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["sample_id", "pool", "status"])
        writer.writerow(["S1", "pool1", "case"])
        writer.writerow(["S2", "pool2", "comparator"])

    result = intake.decompress_csv_gzip(source, destination)

    assert result["row_count"] == 2
    assert result["column_count"] == 3
    assert result["columns"] == ["sample_id", "pool", "status"]
    assert result["sha256"] == intake.sha256_file(destination)


def test_csv_gzip_rejects_non_rectangular_metadata(tmp_path: Path) -> None:
    source = tmp_path / "bad.csv.gz"
    destination = tmp_path / "bad.csv"
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write("sample_id,pool,status\nS1,pool1\n")

    with pytest.raises(ValueError, match="expected 3"):
        intake.decompress_csv_gzip(source, destination)


def test_geo_series_matrix_keeps_duplicate_annotation_rows(tmp_path: Path) -> None:
    source = tmp_path / "series_matrix.txt.gz"
    destination = tmp_path / "sample_metadata.csv"
    payload = (
        "!Sample_geo_accession\tGSM1\tGSM2\n"
        "!Sample_title\tSample 1\tSample 2\n"
        "!Sample_characteristics_ch1\tcondition: ICANS\tcondition: comparator\n"
        "!Sample_characteristics_ch1\tpool: 1\tpool: 2\n"
        "!series_matrix_table_begin\n"
    )
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write(payload)

    result = intake.extract_geo_series_matrix(source, destination)

    assert result["sample_count"] == 2
    assert result["geo_accessions"] == ["GSM1", "GSM2"]
    with destination.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["!Sample_characteristics_ch1"] == "condition: ICANS"
    assert rows[0]["!Sample_characteristics_ch1_2"] == "pool: 1"
    assert rows[1]["!Sample_characteristics_ch1"] == "condition: comparator"


def test_geo_series_matrix_rejects_inconsistent_sample_width(tmp_path: Path) -> None:
    source = tmp_path / "bad_series_matrix.txt.gz"
    destination = tmp_path / "sample_metadata.csv"
    payload = (
        "!Sample_geo_accession\tGSM1\tGSM2\n"
        "!Sample_title\tSample 1\n"
        "!series_matrix_table_begin\n"
    )
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write(payload)

    with pytest.raises(ValueError, match="widths differ"):
        intake.extract_geo_series_matrix(source, destination)


def test_stable_acquisition_timestamp_is_retained_for_identical_files(tmp_path: Path) -> None:
    source = {"metadata": {"source_sha256": "a" * 64, "source_bytes": 100}}
    report_path = tmp_path / "report.json"
    expected_time = "2026-12-01T10:00:00+00:00"
    report_path.write_text(
        json.dumps({"acquired_at_utc": expected_time, "files": source}),
        encoding="utf-8",
    )

    assert intake.stable_acquisition_timestamp(report_path, source) == expected_time
    changed = {"metadata": {"source_sha256": "b" * 64, "source_bytes": 100}}
    assert intake.stable_acquisition_timestamp(report_path, changed) != expected_time


def test_registry_update_keeps_toxicity_cohorts_mechanistic_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(intake, "ROOT", tmp_path)
    data_root = tmp_path / "data" / "real"
    candidates = [
        {
            "accession": "GSE269379",
            "quality_gates": ["none of these binary files is staged"],
        },
        {
            "accession": "GSE216005",
            "quality_gates": ["The small Series Matrix file is not a substitute."],
        },
    ]
    registry_path = data_root / "candidate_studies.json"
    registry_path.parent.mkdir(parents=True)
    registry_path.write_text(json.dumps({"candidates": candidates}), encoding="utf-8")

    reports = []
    for accession in ("GSE269379", "GSE216005"):
        cohort_dir = data_root / accession
        cohort_dir.mkdir(parents=True)
        source = cohort_dir / "source.csv.gz"
        source.write_bytes(gzip.compress(b"sample_id,pool\nS1,pool1\n"))
        extracted = cohort_dir / "source.csv"
        extracted.write_text("sample_id,pool\nS1,pool1\n", encoding="utf-8")
        report = {
            "accession": accession,
            "files": {
                "metadata": {
                    "source_url": "https://example.invalid/metadata.csv.gz",
                    "source_filename": source.name,
                    "source_bytes": source.stat().st_size,
                    "source_sha256": intake.sha256_file(source),
                    "metadata_extract": {
                        "filename": extracted.name,
                        "bytes": extracted.stat().st_size,
                        "sha256": intake.sha256_file(extracted),
                        "row_count": 1,
                        "columns": ["sample_id", "pool"],
                    },
                }
            },
        }
        report_path = cohort_dir / "metadata_intake_report.json"
        report_path.write_text(json.dumps(report), encoding="utf-8")
        reports.append(report)

    intake.update_candidate_registry(data_root, reports)
    updated = json.loads(registry_path.read_text(encoding="utf-8"))
    by_accession = {item["accession"]: item for item in updated["candidates"]}

    for accession in ("GSE269379", "GSE216005"):
        assert by_accession[accession]["metadata_in_repository"] is True
        assert by_accession[accession]["metadata_sample_mapping_review"] == "PENDING"
        assert by_accession[accession]["metadata_files"]
        assert any(
            "Patient-to-sample reconciliation" in gate
            for gate in by_accession[accession]["quality_gates"]
        )


def test_csv_gzip_metadata_preserves_unnamed_leading_index_column(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source_with_index.csv.gz"
    destination = tmp_path / "source_with_index.csv"
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["", "sample_id", "pool"])
        writer.writerow(["row-001", "S1", "pool1"])
        writer.writerow(["row-002", "S2", "pool2"])

    result = intake.decompress_csv_gzip(source, destination)

    assert result["row_count"] == 2
    assert result["columns"] == ["source_row_id", "sample_id", "pool"]
    assert result["source_columns"] == ["", "sample_id", "pool"]
    assert result["column_name_normalizations"] == [
        {"index": 0, "source": "", "normalized": "source_row_id"}
    ]
    with destination.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows == [
        ["", "sample_id", "pool"],
        ["row-001", "S1", "pool1"],
        ["row-002", "S2", "pool2"],
    ]


def test_tsv_gzip_sample_mapping_uses_tab_delimiter_and_preserves_values(
    tmp_path: Path,
) -> None:
    source = tmp_path / "pool_sample_ID.csv.gz"
    destination = tmp_path / "pool_sample_ID.csv"
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["cell", "donor_id"])
        writer.writerow(["AAACCTGAGAAACCAT-1", "Donor_01"])
        writer.writerow(["AAACCTGAGAAACCGC-1", "Donor_02"])

    result = intake.decompress_csv_gzip(source, destination, delimiter="\t")

    assert result["delimiter_name"] == "tab"
    assert result["column_count"] == 2
    assert result["columns"] == ["cell", "donor_id"]
    assert result["row_count"] == 2
    with destination.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle, delimiter="\t"))
    assert rows == [
        ["cell", "donor_id"],
        ["AAACCTGAGAAACCAT-1", "Donor_01"],
        ["AAACCTGAGAAACCGC-1", "Donor_02"],
    ]

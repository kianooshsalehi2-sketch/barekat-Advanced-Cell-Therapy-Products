from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from download_geo325315 import (  # noqa: E402
    extract_series_sample_metadata,
    inspect_count_matrix,
    reconcile_matrix_samples,
)


def test_inspect_count_matrix_checks_shape_and_unique_samples(tmp_path: Path) -> None:
    matrix = tmp_path / "counts.csv.gz"
    with gzip.open(matrix, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["gene_id", "GSM1", "GSM2"])
        writer.writerow(["CD19", 5, 7])
        writer.writerow(["MS4A1", 2, 4])

    result = inspect_count_matrix(matrix)

    assert result["feature_id_column"] == "gene_id"
    assert result["sample_count"] == 2
    assert result["feature_row_count"] == 2
    assert result["sample_ids"] == ["GSM1", "GSM2"]
    assert result["row_width_consistent"] is True


def test_series_matrix_annotations_are_exported_per_sample(tmp_path: Path) -> None:
    series = tmp_path / "series_matrix.txt.gz"
    output = tmp_path / "sample_metadata.csv"
    content = (
        "!Sample_geo_accession\tGSM1\tGSM2\n"
        "!Sample_title\tPatient 1\tPatient 2\n"
        "!Sample_characteristics_ch1\tcohort: Discovery\tcohort: Validation\n"
        "!Sample_characteristics_ch1\tresponse: R\tresponse: NR\n"
        "!series_matrix_table_begin\n"
    )
    with gzip.open(series, "wt", encoding="utf-8", newline="") as handle:
        handle.write(content)

    result = extract_series_sample_metadata(series, output)

    assert result["sample_count"] == 2
    assert result["sample_ids"] == ["GSM1", "GSM2"]
    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["geo_accession"] == "GSM1"
    assert rows[0]["!Sample_characteristics_ch1_2"] == "response: R"
    assert rows[1]["!Sample_characteristics_ch1"] == "cohort: Validation"



def test_inspect_count_matrix_rejects_non_integer_counts(tmp_path: Path) -> None:
    matrix = tmp_path / "non_integer.csv.gz"
    with gzip.open(matrix, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["gene_id", "GSM1", "GSM2"])
        writer.writerow(["CD19", 5.5, 7])

    try:
        inspect_count_matrix(matrix)
    except ValueError as exc:
        assert "non-integer" in str(exc)
    else:
        raise AssertionError("A non-integer raw count should fail validation.")


def test_inspect_count_matrix_rejects_duplicate_feature_ids(tmp_path: Path) -> None:
    matrix = tmp_path / "duplicate_features.csv.gz"
    with gzip.open(matrix, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["gene_id", "GSM1", "GSM2"])
        writer.writerow(["CD19", 5, 7])
        writer.writerow(["CD19", 3, 4])

    try:
        inspect_count_matrix(matrix)
    except ValueError as exc:
        assert "duplicate feature IDs" in str(exc)
    else:
        raise AssertionError("Duplicate feature identifiers should fail validation.")


def test_reconcile_matrix_library_ids_to_geo_accessions_one_to_one(
    tmp_path: Path,
) -> None:
    series = tmp_path / "series_matrix.txt.gz"
    metadata_csv = tmp_path / "sample_metadata.csv"
    mapping_csv = tmp_path / "sample_mapping.csv"
    content = (
        "!Sample_geo_accession\tGSM1\tGSM2\n"
        "!Sample_title\tPlasma RNA subject: car_t_cfrna_89\tPlasma RNA subject: car_t_cfrna_260\n"
        "!Sample_description\tLibrary name: car_t_cfrna_89\tLibrary name: car_t_cfrna_260\n"
        "!Sample_characteristics_ch1_2\tresponse: NR\tresponse: R\n"
        "!Sample_characteristics_ch1_3\tbatch: Cohort 1\tbatch: Cohort 3\n"
        "!series_matrix_table_begin\n"
    )
    with gzip.open(series, "wt", encoding="utf-8", newline="") as handle:
        handle.write(content)
    extract_series_sample_metadata(series, metadata_csv)

    result = reconcile_matrix_samples(
        ["car_t_cfrna_89", "car_t_cfrna_260"],
        metadata_csv,
        mapping_csv,
    )

    assert result["method"] == "exact_library_name_in_sample_title_and_description"
    assert result["matched_count"] == 2
    assert result["exact_matrix_library_set_match"] is True
    assert result["direct_matrix_id_to_geo_accession_overlap_count"] == 0
    with mapping_csv.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["matrix_sample_id"] == "car_t_cfrna_89"
    assert rows[0]["geo_accession"] == "GSM1"
    assert rows[0]["response_annotation"] == "response: NR"
    assert rows[1]["cohort_annotation"] == "batch: Cohort 3"


def test_reconcile_matrix_library_ids_rejects_nonmatching_aliases(
    tmp_path: Path,
) -> None:
    series = tmp_path / "series_matrix.txt.gz"
    metadata_csv = tmp_path / "sample_metadata.csv"
    mapping_csv = tmp_path / "sample_mapping.csv"
    content = (
        "!Sample_geo_accession\tGSM1\n"
        "!Sample_title\tPlasma RNA subject: car_t_cfrna_89\n"
        "!Sample_description\tLibrary name: car_t_cfrna_89\n"
        "!Sample_characteristics_ch1_2\tresponse: NR\n"
        "!Sample_characteristics_ch1_3\tbatch: Cohort 1\n"
        "!series_matrix_table_begin\n"
    )
    with gzip.open(series, "wt", encoding="utf-8", newline="") as handle:
        handle.write(content)
    extract_series_sample_metadata(series, metadata_csv)

    import pytest

    with pytest.raises(ValueError, match="not an exact one-to-one match"):
        reconcile_matrix_samples(
            ["car_t_cfrna_89", "car_t_cfrna_missing"],
            metadata_csv,
            mapping_csv,
        )

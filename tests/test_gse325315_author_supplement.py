import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.download_geo325315 import (
    inspect_official_normalized_matrix,
    inspect_official_sample_metadata,
    reconcile_author_sample_ids,
)
from scripts.train_gse325315_cfrna_baseline import (
    ExpressionFilter,
    build_patient_manifest,
    load_normalized_matrix,
)


def _write_tsv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def _write_mapping_and_geo(tmp_path: Path, *, author_response: str = "R"):
    mapping_path = tmp_path / "mapping.csv"
    metadata_path = tmp_path / "geo.csv"
    official_path = tmp_path / "official.tsv"
    mapping = [
        {
            "matrix_sample_id": "car_t_cfrna_001",
            "geo_accession": "GSM000001",
            "cohort_annotation": "batch:Cohort 1",
            "response_annotation": "response:R",
            "sample_title": "subject: car_t_cfrna_001",
            "sample_description": "Library name: car_t_cfrna_001",
        }
    ]
    geo = [
        {
            "geo_accession": "GSM000001",
            "!Sample_geo_accession": "GSM000001",
            "!Sample_title": mapping[0]["sample_title"],
            "!Sample_description": mapping[0]["sample_description"],
        }
    ]
    official = [
        {
            "sample_id": "car_t_cfrna_001_bp150x150",
            "cohort": "Cohort 1",
            "timepoint": "leuk",
            "response": author_response,
            "pfs_days": "NA",
            "pfs_event": "0",
            "km_include": "TRUE",
            "pfs_time_km_days": "500",
            "last_fu_days": "500",
            "pfs_time_fu_days": "500",
            "days_to_death": "NA",
            "response_pd_new": "R",
            "in_12mo_cohort": "TRUE",
        }
    ]
    with mapping_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(mapping[0]))
        writer.writeheader()
        writer.writerows(mapping)
    with metadata_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(geo[0]))
        writer.writeheader()
        writer.writerows(geo)
    _write_tsv(official_path, official)
    return mapping_path, metadata_path, official_path


def test_author_supplement_fields_are_joined_by_matrix_library(tmp_path):
    mapping, geo, official = _write_mapping_and_geo(tmp_path)
    manifest, report = build_patient_manifest(
        mapping, geo, official_metadata_path=official, strict_study_design=False
    )
    assert manifest[0]["source_pfs_event"] == "0"
    assert manifest[0]["source_pfs_time_fu_days"] == "500"
    assert manifest[0]["source_response_pd_new"] == "R"
    assert report["follow_up_and_censoring"]["sample_records"] == 1
    assert report["follow_up_and_censoring"]["time_to_event_modeling"].startswith("not_performed")


def test_author_supplement_must_agree_with_geo_primary_response(tmp_path):
    mapping, geo, official = _write_mapping_and_geo(tmp_path, author_response="NR")
    with pytest.raises(ValueError, match="cohort/timepoint/response disagree"):
        build_patient_manifest(
            mapping, geo, official_metadata_path=official, strict_study_design=False
        )


def test_unknown_secondary_response_is_preserved_without_overwriting_primary_label(tmp_path):
    mapping, geo, official = _write_mapping_and_geo(tmp_path)
    with official.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert len(rows) == 1
    rows[0]["response_pd_new"] = "UNK"
    _write_tsv(official, rows)

    manifest, report = build_patient_manifest(
        mapping, geo, official_metadata_path=official, strict_study_design=False
    )

    assert manifest[0]["response_label"] == "R"
    assert manifest[0]["source_response_pd_new"] == "UNK"
    assert report["follow_up_and_censoring"]["response_pd_new_unknown_count"] == 1
    assert report["follow_up_and_censoring"]["time_to_event_modeling"].startswith("not_performed")


def test_official_metadata_validator_requires_91_unique_subjects(tmp_path):
    path = tmp_path / "official.tsv"
    rows = []
    cohorts = ["Cohort 1"] * 28 + ["Cohort 2"] * 28 + ["Cohort 3"] * 35
    for i, cohort in enumerate(cohorts):
        response = "R" if i < 64 else "NR"
        rows.append(
            {
                "sample_id": f"car_t_cfrna_{i:03d}_bp150x150",
                "cohort": cohort,
                "timepoint": "leuk" if cohort == "Cohort 1" else "PRE",
                "response": response,
                "pfs_days": "NA",
                "pfs_event": "0" if 56 <= i < 60 else ("1" if i >= 57 or i in {53, 54, 55} else "0"),
                "km_include": "FALSE" if 56 <= i < 60 or i in {85, 86} else "TRUE",
                "pfs_time_km_days": "500",
                "last_fu_days": "28" if 56 <= i < 60 else "500",
                "pfs_time_fu_days": str([113, 28, 120, 99][i - 56]) if 56 <= i < 60 else "500",
                "days_to_death": "NA",
                "response_pd_new": "UNK" if 56 <= i < 60 else response,
                "in_12mo_cohort": "FALSE" if 56 <= i < 60 or i in {87, 88} else "TRUE",
            }
        )
    _write_tsv(path, rows)
    result = inspect_official_sample_metadata(path)
    assert result["record_count"] == 91
    assert result["cohort_counts"] == {"Cohort 1": 28, "Cohort 2": 28, "Cohort 3": 35}
    assert result["response_counts"] == {"NR": 27, "R": 64}
    assert result["unknown_response_pd_new_count"] == 4
    assert result["km_include_counts"] == {"FALSE": 6, "TRUE": 85}
    assert result["in_12mo_cohort_counts"] == {"FALSE": 6, "TRUE": 85}
    unknown = [row for row in rows if row["response_pd_new"] == "UNK"]
    assert all(row["cohort"] == "Cohort 3" and row["response"] == "R" for row in unknown)
    assert all(row["km_include"] == "FALSE" for row in unknown)
    assert all(row["in_12mo_cohort"] == "FALSE" for row in unknown)
    assert all(row["pfs_event"] == "0" and row["pfs_days"] == "NA" for row in unknown)
    assert {row["pfs_time_fu_days"] for row in unknown} == {"113", "28", "120", "99"}


def test_normalized_matrix_loader_requires_exact_sample_set(tmp_path):
    import gzip

    path = tmp_path / "normalized.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write("gene_id\tcar_t_cfrna_001\tcar_t_cfrna_002\n")
        handle.write("ENSG000001\t0.1\t0.9\n")
        handle.write("ENSG000002\t1.2\t0.2\n")
    matrix, sample_ids, features = load_normalized_matrix(
        path, {"car_t_cfrna_001", "car_t_cfrna_002"}
    )
    assert matrix.shape == (2, 2)
    assert set(sample_ids) == {"car_t_cfrna_001", "car_t_cfrna_002"}
    assert features == ["ENSG000001", "ENSG000002"]


def test_expression_filter_is_fitted_on_training_rows_only():
    import numpy as np

    training = np.asarray(
        [
            [0.30, 0.10, 0.90],
            [0.40, 0.20, 0.80],
            [0.10, 0.15, 0.70],
            [0.20, 0.10, 0.60],
        ]
    )
    selector = ExpressionFilter(min_value=0.25, min_fraction=0.25).fit(training)
    assert selector.get_support().tolist() == [True, False, True]
    transformed = selector.transform(np.asarray([[0.0, 0.0, 0.5]]))
    assert transformed.shape == (1, 2)


def test_official_normalized_matrix_validator_checks_samples_and_numeric_values(tmp_path):
    import gzip

    path = tmp_path / "official_norm.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write("gene_id\tcar_t_cfrna_001\tcar_t_cfrna_002\n")
        handle.write("ENSG000001\t0.1\t0.9\n")
        handle.write("ENSG000002\t1.2\t0.2\n")
    result = inspect_official_normalized_matrix(
        path, {"car_t_cfrna_001", "car_t_cfrna_002"}
    )
    assert result["sample_count"] == 2
    assert result["sample_set_complete"] is True
    assert result["feature_row_count"] == 2
    assert result["all_values_finite_numeric"] is True
    assert result["matrix_integrity_valid"] is True
    assert result["row_width_error_count"] is None
    assert "not_separately_counted" in result["row_width_audit"]


def test_official_normalized_matrix_validator_fails_closed_on_unparseable_matrix(tmp_path):
    path = tmp_path / "unparseable_norm.tsv.gz"
    path.write_bytes(b"not-a-valid-gzip-stream")
    result = inspect_official_normalized_matrix(
        path, {"car_t_cfrna_001", "car_t_cfrna_002"}
    )
    assert result["sample_count"] == 0
    assert result["sample_set_complete"] is False
    assert result["matrix_integrity_valid"] is False
    assert result["row_width_error_count"] is None
    assert result["status"].startswith("source_matrix_parse_error:")

def test_official_normalized_matrix_validator_reports_missing_author_sample(tmp_path):
    import gzip

    path = tmp_path / "partial_norm.tsv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write("gene_id\tcar_t_cfrna_001\tcar_t_cfrna_002\n")
        handle.write("ENSG000001\t0.1\t0.9\n")
    result = inspect_official_normalized_matrix(
        path, {"car_t_cfrna_001", "car_t_cfrna_002", "car_t_cfrna_003"}
    )
    assert result["sample_count"] == 2
    assert result["sample_set_complete"] is False
    assert result["missing_author_sample_ids"] == ["car_t_cfrna_003"]


def test_author_sample_suffix_crosswalk_is_exact_and_one_to_one(tmp_path):
    mapping_path, _, official_path = _write_mapping_and_geo(tmp_path)
    output_path = tmp_path / "author_mapping.csv"
    result = reconcile_author_sample_ids(
        ["car_t_cfrna_001"], official_path, mapping_path, output_path
    )
    assert result["record_count"] == 1
    assert result["suffix"] == "_bp150x150"
    assert result["mapping_method"] == (
        "exact_terminal_assay_suffix_removal_then_exact_geo_library_join"
    )
    assert result["unique_geo_accession_count"] == 1
    with output_path.open("r", encoding="utf-8", newline="") as handle:
        row = next(csv.DictReader(handle))
    assert row["matrix_sample_id"] == "car_t_cfrna_001"
    assert row["author_sample_id"] == "car_t_cfrna_001_bp150x150"
    assert row["geo_accession"] == "GSM000001"

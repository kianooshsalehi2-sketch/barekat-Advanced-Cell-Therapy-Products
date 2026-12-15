import csv
from pathlib import Path

import pytest

from scripts.download_geo325315 import inspect_official_sample_metadata
from scripts.train_gse325315_cfrna_baseline import build_patient_manifest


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
            "sample_id": "car_t_cfrna_001",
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


def test_official_metadata_validator_requires_91_unique_subjects(tmp_path):
    path = tmp_path / "official.tsv"
    rows = []
    cohorts = ["Cohort 1"] * 28 + ["Cohort 2"] * 28 + ["Cohort 3"] * 35
    for i, cohort in enumerate(cohorts):
        response = "R" if i < 64 else "NR"
        rows.append(
            {
                "sample_id": f"car_t_cfrna_{i:03d}",
                "cohort": cohort,
                "timepoint": "leuk" if cohort == "Cohort 1" else "PRE",
                "response": response,
                "pfs_days": "NA",
                "pfs_event": "0",
                "km_include": "TRUE",
                "pfs_time_km_days": "500",
                "last_fu_days": "500",
                "pfs_time_fu_days": "500",
                "days_to_death": "NA",
                "response_pd_new": "UNK" if i >= 87 else response,
                "in_12mo_cohort": "TRUE",
            }
        )
    _write_tsv(path, rows)
    result = inspect_official_sample_metadata(path)
    assert result["record_count"] == 91
    assert result["cohort_counts"] == {"Cohort 1": 28, "Cohort 2": 28, "Cohort 3": 35}
    assert result["response_counts"] == {"NR": 27, "R": 64}
    assert result["unknown_response_pd_new_count"] == 4

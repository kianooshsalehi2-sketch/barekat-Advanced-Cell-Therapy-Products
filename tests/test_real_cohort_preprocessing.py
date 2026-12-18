"""Tests for assay-specific normalization and patient-level split invariants."""
from __future__ import annotations

import csv
import gzip
import io
import tarfile
from pathlib import Path

import numpy as np
import pytest
from scipy import sparse
from scipy.io import mmwrite

from scripts.real_data_intake.preprocess import (
    log1p_cpm,
    read_gzip_csv,
    process_gse267097,
    process_gse267097_if_available,
    process_gse248835,
    process_gse325315,
    stratified_patient_splits,
    validate_gse267097_pretreatment_sample,
)


def write_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
    delimiter: str = ",",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


def write_gzip_csv(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
    delimiter: str = ",",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


def test_patient_splits_are_deterministic_exhaustive_and_stratified() -> None:
    rows = [
        {"patient_id_pseudonym": f"P{i:02d}", "response_label": "R" if i < 20 else "NR"}
        for i in range(30)
    ]
    first = stratified_patient_splits(rows, ["train", "validation", "test"], [0.7, 0.15, 0.15])
    second = stratified_patient_splits(rows, ["train", "validation", "test"], [0.7, 0.15, 0.15])

    assert first == second
    assert set(first) == {row["patient_id_pseudonym"] for row in rows}
    assert len(first) == len(rows)
    for role in {"train", "validation", "test"}:
        assigned = [row for row in rows if first[row["patient_id_pseudonym"]] == role]
        assert assigned


def test_log1p_cpm_rejects_negative_or_zero_library_size() -> None:
    values = log1p_cpm(np.asarray([[10, 0], [5, 5]], dtype=np.int64))
    assert values.shape == (2, 2)
    assert values[0, 0] == pytest.approx(np.log1p(10 / 15 * 1_000_000))
    with pytest.raises(ValueError, match="negative"):
        log1p_cpm(np.asarray([[1, -1]], dtype=np.int64))
    with pytest.raises(ValueError, match="zero library size"):
        log1p_cpm(np.asarray([[1, 0]], dtype=np.int64))


def test_cf_rna_processing_keeps_cohort_three_external(tmp_path: Path) -> None:
    source = tmp_path / "data/raw/GSE325315/GSE325315_counts_raw_cart_paper.csv.gz"
    source.parent.mkdir(parents=True)
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["gene_id", "S1", "S2", "S3", "S4"])
        writer.writerows([["ENSG1", 10, 20, 30, 40], ["ENSG2", 5, 0, 10, 20]])

    crosswalk = [
        {"matrix_column": "s1", "subject_id_pseudonym": "P1", "response_label": "R", "cohort": "Cohort 1"},
        {"matrix_column": "s2", "subject_id_pseudonym": "P2", "response_label": "NR", "cohort": "Cohort 1"},
        {"matrix_column": "s3", "subject_id_pseudonym": "P3", "response_label": "R", "cohort": "Cohort 2"},
        {"matrix_column": "s4", "subject_id_pseudonym": "P4", "response_label": "NR", "cohort": "Cohort 3"},
    ]
    write_csv(
        tmp_path / "data/processed/GSE325315/patient_outcome_crosswalk.csv",
        list(crosswalk[0]),
        crosswalk,
    )

    result = process_gse325315(tmp_path, tmp_path / "processed")
    assert result["status"] == "PASS"
    assert result["feature_count"] == 2
    assert result["patient_count"] == 4
    assert result["split_report"]["all_patients_assigned_once"] is True
    with (tmp_path / "processed/GSE325315/patient_split_manifest.csv").open(encoding="utf-8") as handle:
        split_rows = list(csv.DictReader(handle))
    assert next(row for row in split_rows if row["cohort"] == "Cohort 3")["split"] == (
        "study_reported_external_validation"
    )


def _gzip_bytes(content: bytes) -> bytes:
    return gzip.compress(content)


def test_scrna_is_pseudobulked_before_patient_split_and_excludes_controls(tmp_path: Path) -> None:
    archive_path = tmp_path / "data/raw/GSE267097/GSE267097_RAW.tar"
    archive_path.parent.mkdir(parents=True)
    metadata_path = tmp_path / "data/raw/GSE267097/GSE267097_GEO_metadata.tsv.gz"
    metadata_fields = [
        "",
        "BARCODE",
        "Library",
        "Patient_ID",
        "patient_barcode",
        "status",
        "response_1m_or_3m",
    ]
    metadata_rows = [
        {"": "1", "BARCODE": "C1", "Library": "libA", "Patient_ID": "P1", "patient_barcode": "Sample_A_C1", "status": "Patient", "response_1m_or_3m": "R"},
        {"": "2", "BARCODE": "C2", "Library": "libA", "Patient_ID": "P1", "patient_barcode": "Sample_A_C2", "status": "Patient", "response_1m_or_3m": "R"},
        {"": "3", "BARCODE": "C3", "Library": "libA", "Patient_ID": "P2", "patient_barcode": "Sample_A_C3", "status": "Patient", "response_1m_or_3m": "NR"},
        {"": "4", "BARCODE": "C4", "Library": "libA", "Patient_ID": "H1", "patient_barcode": "Sample_A_C4", "status": "Healthy", "response_1m_or_3m": "Healthy"},
        {"": "5", "BARCODE": "X1", "Library": "libB", "Patient_ID": "P1", "patient_barcode": "Alias_B_X1", "status": "Patient", "response_1m_or_3m": "R"},
        {"": "6", "BARCODE": "X2", "Library": "libB", "Patient_ID": "P3", "patient_barcode": "Alias_B_X2", "status": "Patient", "response_1m_or_3m": "NR"},
    ]
    write_gzip_csv(metadata_path, metadata_fields, metadata_rows, delimiter="\t")

    crosswalk = [
        {"patient_id_pseudonym": "P1", "source_patient_alias": "A", "response_label": "R", "product": "NOV", "car_costimulation": "41BB"},
        {"patient_id_pseudonym": "P2", "source_patient_alias": "B", "response_label": "NR", "product": "GIL", "car_costimulation": "CD28"},
        {"patient_id_pseudonym": "P3", "source_patient_alias": "C", "response_label": "NR", "product": "POC", "car_costimulation": "CD28"},
    ]
    write_csv(
        tmp_path / "data/processed/GSE267097/patient_outcome_crosswalk.csv",
        list(crosswalk[0]),
        crosswalk,
    )
    file_names = [
        "GSM0001_libA_matrix.mtx.gz",
        "GSM0001_libA_barcodes.tsv.gz",
        "GSM0001_libA_features.tsv.gz",
        "GSM0002_libB_matrix.mtx.gz",
        "GSM0002_libB_barcodes.tsv.gz",
        "GSM0002_libB_features.tsv.gz",
    ]
    inventory = tmp_path / "data/interim/GSE267097/file_inventory.txt"
    inventory.parent.mkdir(parents=True)
    inventory.write_text("\n".join(file_names) + "\n", encoding="utf-8")
    write_csv(
        tmp_path / "data/interim/GSE267097/geo_sample_manifest.tsv",
        ["geo_sample_id", "title", "source_name_ch1", "characteristics"],
        [
            {
                "geo_sample_id": "GSM0001",
                "title": "pre-treatment PBMCs, libA_gene_expression",
                "source_name_ch1": "Peripheral Blood",
                "characteristics": "tissue: Peripheral Blood | cell type: PBMCs | library type: GEX",
            },
            {
                "geo_sample_id": "GSM0002",
                "title": "Anna_CART_6_gene_expression",
                "source_name_ch1": "Peripheral Blood",
                "characteristics": "tissue: Peripheral Blood | cell type: PBMCs | library type: GEX",
            },
        ],
        delimiter="\t",
    )

    matrix_buffer = io.BytesIO()
    mmwrite(
        matrix_buffer,
        sparse.coo_matrix(
            np.asarray([[1, 2, 3, 4, 5], [0, 1, 1, 2, 3], [9, 9, 9, 9, 9]], dtype=np.int32)
        ),
    )
    payloads = [
        _gzip_bytes(matrix_buffer.getvalue()),
        _gzip_bytes(b"C1\nC2\nC3\nC4\nC5_UNANNOTATED\n"),
        _gzip_bytes(
            b"ENSG1\tGene1\tGene Expression\n"
            b"ENSG2\tGene2\tGene Expression\n"
            b"ADT1\tCD3\tAntibody Capture\n"
        ),
        _gzip_bytes(matrix_buffer.getvalue()),
        _gzip_bytes(b"X1\nX2\n"),
        _gzip_bytes(
            b"ENSG1\tGene1\tGene Expression\n"
            b"ENSG2\tGene2\tGene Expression\n"
            b"ADT1\tCD3\tAntibody Capture\n"
        ),
    ]
    with tarfile.open(archive_path, "w:") as archive:
        for name, payload in zip(file_names, payloads, strict=True):
            member = tarfile.TarInfo(name)
            member.size = len(payload)
            archive.addfile(member, io.BytesIO(payload))

    result = process_gse267097(tmp_path, tmp_path / "processed")
    assert result["status"] == "PASS"
    assert result["patient_count"] == 2
    assert result["patient_cells_aggregated"] == 3
    assert result["healthy_control_cells_excluded"] == 1
    assert result["unannotated_raw_cells_excluded"] == 1
    assert result["annotated_metadata_cell_coverage_fraction"] == 1.0
    assert result["matrix_cells_processed"] == 5
    assert result["matrix_libraries_available"] == 2
    assert result["matrix_libraries_processed"] == 1
    assert result["matrix_libraries_excluded_nonbaseline_or_ambiguous"] == 1
    assert result["raw_cells_in_excluded_nonbaseline_or_ambiguous_libraries"] == 2
    assert result["annotated_cell_rows_all_libraries"] == 6
    assert result["annotated_cell_rows_baseline_eligible"] == 4
    assert result["annotated_metadata_rows_excluded_by_library"] == {"libB": 2}
    assert result["patient_count_crosswalk"] == 3
    assert result["patient_count"] == 2
    assert result["patients_excluded_without_verified_baseline_cells"] == 1
    assert result["matrix_sample_evidence"][0]["geo_accession"] == "GSM0001"
    assert result["matrix_sample_exclusion_evidence"][0]["geo_accession"] == "GSM0002"
    assert result["feature_count_gene_expression"] == 2
    assert result["split_report"]["all_patients_assigned_once"] is True
    with gzip.open(tmp_path / "processed/GSE267097/patient_pseudobulk_counts.csv.gz", "rt") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["gene_id", "gene_name", "P1", "P2"]
    assert rows[1] == ["ENSG1", "Gene1", "3", "3"]



@pytest.mark.parametrize(
    "title",
    [
        "pre-treatment PBMCs, Library_6_gene_expression",
        "pretreatment peripheral blood, sample_1",
        "baseline PBMCs, patient_2",
        "Apheresis PBMCs, baseline sample",
    ],
)
def test_gse267097_accepts_explicit_baseline_pbmc_titles(title: str) -> None:
    validate_gse267097_pretreatment_sample(
        {
            "title": title,
            "source_name_ch1": "Peripheral Blood",
            "characteristics": "tissue: Peripheral Blood | cell type: PBMCs",
        },
        "GSM0001",
    )


@pytest.mark.parametrize(
    "title",
    [
        "Infusion product, RNA, CAR122",
        "PBMCs, Day 7, CAR116",
        "PBMCs, Day 14, CAR147",
        "PBMCs, 6mo post-CAR T, P10",
        "PBMCs, unknown collection",
    ],
)
def test_gse267097_rejects_infusion_post_treatment_and_ambiguous_titles(title: str) -> None:
    with pytest.raises(ValueError, match="not baseline|does not explicitly identify"):
        validate_gse267097_pretreatment_sample(
            {
                "title": title,
                "source_name_ch1": "Peripheral Blood",
                "characteristics": "tissue: Peripheral Blood | cell type: PBMCs",
            },
            "GSM0001",
        )


def test_gse267097_rejects_non_pbmc_even_if_title_says_baseline() -> None:
    with pytest.raises(ValueError, match="not documented as peripheral-blood PBMCs"):
        validate_gse267097_pretreatment_sample(
            {
                "title": "pre-treatment PBMCs, library 1",
                "source_name_ch1": "Infusion product",
                "characteristics": "cell type: CART cells",
            },
            "GSM0001",
        )


def test_optional_scrna_archive_is_reported_as_partial_not_a_pipeline_crash(tmp_path: Path) -> None:
    metadata = tmp_path / "data/raw/GSE267097/GSE267097_GEO_metadata.tsv.gz"
    metadata.parent.mkdir(parents=True)
    metadata.write_bytes(b"metadata placeholder")

    result = process_gse267097_if_available(tmp_path, tmp_path / "processed")

    assert result["status"] == "SKIPPED_RAW_ARCHIVE_NOT_DOWNLOADED"
    assert result["metadata_present"] is True
    assert result["raw_archive_present"] is False
    assert result["model_ready"] is False



def test_gse248835_preserves_normalized_values_and_splits_labeled_axi_cel_only(tmp_path: Path) -> None:
    matrix = tmp_path / "data/raw/GSE248835/GSE248835_Normalized_data.csv.gz"
    matrix.parent.mkdir(parents=True)
    with gzip.open(matrix, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["", "P1_01", "P2_02", "P3_03", "P4_04", "P5_05", "P6_06"])
        writer.writerow(["gene_a", "10.5", "20.25", "30.75", "40.0", "50.0", "60.0"])
        writer.writerow(["gene_b", "1.1", "2.2", "3.3", "4.4", "5.5", "6.6"])

    crosswalk_path = tmp_path / "data/processed/GSE248835/patient_outcome_crosswalk.csv"
    crosswalk_path.parent.mkdir(parents=True)
    fields = [
        "patient_id_pseudonym", "geo_sample_id", "matrix_sample_column",
        "treatment_arm", "endpoint_label_axi_cel", "eligible_for_axi_cel_response_analysis",
    ]
    rows = [
        {"patient_id_pseudonym": "A1", "geo_sample_id": "GSM1", "matrix_sample_column": "P1_01", "treatment_arm": "Axicabtagene Ciloleucel", "endpoint_label_axi_cel": "sustained_response", "eligible_for_axi_cel_response_analysis": "true"},
        {"patient_id_pseudonym": "A2", "geo_sample_id": "GSM2", "matrix_sample_column": "P2_02", "treatment_arm": "Axicabtagene Ciloleucel", "endpoint_label_axi_cel": "sustained_response", "eligible_for_axi_cel_response_analysis": "true"},
        {"patient_id_pseudonym": "A3", "geo_sample_id": "GSM3", "matrix_sample_column": "P3_03", "treatment_arm": "Axicabtagene Ciloleucel", "endpoint_label_axi_cel": "treatment_failure", "eligible_for_axi_cel_response_analysis": "true"},
        {"patient_id_pseudonym": "A4", "geo_sample_id": "GSM4", "matrix_sample_column": "P4_04", "treatment_arm": "Axicabtagene Ciloleucel", "endpoint_label_axi_cel": "treatment_failure", "eligible_for_axi_cel_response_analysis": "true"},
        {"patient_id_pseudonym": "A5", "geo_sample_id": "GSM5", "matrix_sample_column": "P5_05", "treatment_arm": "Axicabtagene Ciloleucel", "endpoint_label_axi_cel": "unclassified", "eligible_for_axi_cel_response_analysis": "false"},
        {"patient_id_pseudonym": "S1", "geo_sample_id": "GSM6", "matrix_sample_column": "P6_06", "treatment_arm": "Standard of Care Chemotherapy", "endpoint_label_axi_cel": "not_applicable_soc_comparator", "eligible_for_axi_cel_response_analysis": "false"},
    ]
    with crosswalk_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    result = process_gse248835(tmp_path, tmp_path / "processed")

    assert result["status"] == "PASS"
    assert result["eligible_axi_cel_patient_count"] == 4
    assert result["excluded_soc_comparator_count"] == 1
    assert result["excluded_unclassified_axi_cel_count"] == 1
    assert result["feature_count"] == 2
    assert result["split_report"]["all_patients_assigned_once"] is True

    output = tmp_path / "processed/GSE248835/axi_cel_labeled_normalized_expression.csv.gz"
    out_header, out_rows = read_gzip_csv(output, ",")
    assert out_header[:4] == ["patient_id_pseudonym", "response_label", "geo_sample_id", "matrix_sample_column"]
    assert {row[0] for row in out_rows} == {"A1", "A2", "A3", "A4"}
    # Source-normalized numeric values are preserved exactly as strings, without extra scaling.
    assert out_rows[0][4:] == ["10.5", "1.1"]
    assert out_rows[0][1] == "R"

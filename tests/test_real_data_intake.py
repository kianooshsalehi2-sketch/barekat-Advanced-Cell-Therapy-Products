"""Tests for real GEO dataset intake and assay-aware table QC."""

import gzip

from scripts.real_data_intake.intake import FILES, inspect_table
from scripts.real_data_intake.reconcile import reconcile_gse248835


def test_gse248835_is_registered_with_public_matrix_and_metadata():
    files = {item["name"]: item for item in FILES["GSE248835"]}
    assert "GSE248835_Normalized_data.csv.gz" in files
    assert "GSE248835_series_matrix.txt.gz" in files
    assert "GSE248835_family.soft.gz" in files
    assert files["GSE248835_Normalized_data.csv.gz"]["allow_negative"] is True


def test_signed_normalized_matrix_is_not_flagged_as_invalid_negative_counts(tmp_path):
    source = tmp_path / "signed.csv.gz"
    processed = tmp_path / "processed.csv.gz"
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write("feature,sample_1,sample_2\n")
        handle.write("gene_a,-0.5,1.2\n")
        handle.write("gene_b,0.2,0.4\n")

    report = inspect_table(
        source,
        ",",
        "GSE248835",
        "normalized_expression",
        processed,
        allow_negative=True,
    )

    assert report["negative_numeric_cells"] == 1
    assert report["numeric_sign_policy"] == "SIGNED_VALUES_ALLOWED"
    assert report["checks"]["numeric_sign_policy_respected"] is True
    assert report["checks"]["nonnegative_numeric_values"] is None
    assert report["checks"]["rectangular_table"] is True
    assert processed.is_file()


def test_gse248835_reconciliation_stays_blocked_without_verified_crosswalk(tmp_path):
    manifest = tmp_path / "data/interim/GSE248835/geo_sample_manifest.tsv"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        "geo_sample_id\\ttitle\\tcharacteristics\\nGSM0001\\tAxi-cel sample\\ttreatment: axi-cel\\n",
        encoding="utf-8",
    )

    result = reconcile_gse248835(tmp_path)

    assert result["status"] == "PENDING_SAMPLE_OUTCOME_CROSSWALK"
    assert result["sample_records"] == 1
    assert result["patient_outcome_mapping_confirmed"] is False

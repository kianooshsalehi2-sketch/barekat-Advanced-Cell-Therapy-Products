"""Schema and fail-closed tests for the GSE248835 public tumor-expression intake."""
import gzip
from pathlib import Path
import pytest
from scripts import ingest_gse248835_tumor_nano as intake
from scripts.ingest_gse248835_tumor_nano import audit_cohort, parse_series_matrix


def _write_matrix(path: Path):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        stream.write("!Sample_geo_accession\tGSM000001\tGSM000002\n")
        stream.write('!Sample_title\t"Sample A"\t"Sample B"\n')
        stream.write('!Sample_characteristics_ch1\t"treatment arm: Axicabtagene Ciloleucel"\t"treatment arm: Axicabtagene Ciloleucel"\n')
        stream.write('!Sample_characteristics_ch1\t"visit: Screening"\t"visit: Screening"\n')
        stream.write("!series_matrix_table_begin\n")
        stream.write("ID_REF\tGSM000001\tGSM000002\n")
        stream.write("1\t1.1\t2.2\n")
        stream.write("!series_matrix_table_end\n")


def test_series_matrix_parser_preserves_sample_order_and_characteristics(tmp_path):
    matrix = tmp_path / "series_matrix.txt.gz"
    _write_matrix(matrix)
    samples, features = parse_series_matrix(matrix, expected_features=1)
    assert [row["geo_accession"] for row in samples] == ["GSM000001", "GSM000002"]
    assert samples[0]["treatmentarm"] == "Axicabtagene Ciloleucel"
    assert samples[0]["visit"] == "Screening"
    assert features == [("1", ["1.1", "2.2"])]


def test_series_matrix_parser_rejects_misaligned_sample_columns(tmp_path):
    matrix = tmp_path / "bad.txt.gz"
    with gzip.open(matrix, "wt", encoding="utf-8") as stream:
        stream.write("!Sample_geo_accession\tGSM000001\tGSM000002\n")
        stream.write("!series_matrix_table_begin\n")
        stream.write("ID_REF\tGSM000001\n1\t1.0\n!series_matrix_table_end\n")
    with pytest.raises(ValueError, match="metadata has"):
        parse_series_matrix(matrix, expected_features=1)


def test_cohort_audit_refuses_unmatched_cohort_size():
    with pytest.raises(ValueError, match="Expected 256 samples"):
        audit_cohort([{"geo_accession": "GSM1"}], [("1", ["1.0"])])


def test_platform_parser_preserves_all_declared_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "EXPECTED_FEATURES", 2)
    platform = tmp_path / "GPL33963_family.soft"
    platform.write_text(
        "!platform_table_begin\n"
        "ID\\tGene_Signature_Name\\tORF\\tGB_ACC\\tNS Probe ID\\tAnalyte Type\\tSPOT_ID\n"
        "1\\tGENE_A\\tORF_A\\tACC_A\\tPROBE_A\\tmRNA\\tSPOT_A\n"
        "2\\tGENE_B\\tORF_B\\tACC_B\\tPROBE_B\\tmRNA\\tSPOT_B\n"
        "!platform_table_end\n",
        encoding="utf-8",
    )
    rows = intake.parse_platform_soft(platform)
    assert [row["ID"] for row in rows] == ["1", "2"]


def test_platform_parser_fails_closed_on_missing_annotation_row(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "EXPECTED_FEATURES", 2)
    platform = tmp_path / "incomplete.soft"
    platform.write_text(
        "!platform_table_begin\n"
        "ID\\tGene_Signature_Name\\tORF\\tGB_ACC\\tNS Probe ID\\tAnalyte Type\\tSPOT_ID\n"
        "1\\tGENE_A\\tORF_A\\tACC_A\\tPROBE_A\\tmRNA\\tSPOT_A\n"
        "!platform_table_end\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Expected 2 platform annotations"):
        intake.parse_platform_soft(platform)

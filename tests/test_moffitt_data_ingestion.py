import gzip
from pathlib import Path

import pandas as pd

from scripts.download_moffitt_assay_cohorts import (
    audit_expression_frame,
    parse_series_matrix_expression,
    parse_series_matrix_metadata,
)


def _write_gzip(path: Path, content: str) -> None:
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(content)


def test_parse_series_matrix_metadata_keeps_insufficient_followup_distinct(tmp_path):
    path = tmp_path / "GSE153437_series_matrix.txt.gz"
    content = (
        '!Sample_geo_accession\t"GSM1"\t"GSM2"\n'
        '!Sample_title\t"EXP900RNA1"\t"EXP900RNA2"\n'
        '!Sample_description\t"06S1"\t"06S2"\n'
        '!Sample_characteristics_ch1\t"response: DR"\t"response: Insufficient Followup"\n'
        '!Sample_characteristics_ch1\t"severe_neurotoxicity_grade3_4: Low"\t"severe_neurotoxicity_grade3_4: High"\n'
    )
    _write_gzip(path, content)
    records = parse_series_matrix_metadata(path, "GSE153437", expected_count=2)

    assert records[0]["experiment_id"] == "EXP900RNA1"
    assert records[0]["response"] == "DR"
    assert records[1]["response"] == "Insufficient Followup"
    assert records[1]["neurotoxicity"] == "High"


def test_parse_series_matrix_expression_extracts_only_numeric_table(tmp_path):
    path = tmp_path / "GSE153438_series_matrix.txt.gz"
    content = (
        "!Series_title\tTest\n"
        "!series_matrix_table_begin\n"
        "ID_REF\tGSM1\tGSM2\n"
        "LTB\t10\t20\n"
        "STAB1\t3.5\t4.5\n"
        "!series_matrix_table_end\n"
    )
    _write_gzip(path, content)
    frame = parse_series_matrix_expression(path)

    assert list(frame.columns) == ["ID_REF", "GSM1", "GSM2"]
    assert frame.shape == (2, 3)


def test_audit_expression_frame_rejects_sample_mapping_mismatch(tmp_path):
    path = tmp_path / "matrix.csv.gz"
    path.write_bytes(b"fixture")
    frame = pd.DataFrame(
        {
            "GencodeID": ["ENSG1", "ENSG2"],
            "GeneType": ["protein_coding", "protein_coding"],
            "GeneName": ["LTB", "STAB1"],
            "06S1": ["1.0", "2.0"],
        }
    )
    records = [
        {
            "gsm_accession": "GSM1",
            "sample_title": "EXP900RNA1",
            "sample_description": "06S2",
            "experiment_id": "EXP900RNA1",
            "response": "DR",
            "neurotoxicity": "Low",
        }
    ]

    try:
        audit_expression_frame(
            frame,
            accession="GSE153437",
            records=records,
            matrix_path=path,
        )
    except ValueError as exc:
        assert "expression columns do not exactly match GEO samples" in str(exc)
    else:
        raise AssertionError("Expected mismatched sample columns to be rejected.")

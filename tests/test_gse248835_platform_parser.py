"""Regression tests for the GEO GPL33963 SOFT platform parser."""

import pytest

from scripts import ingest_gse248835_tumor_nano as intake


def test_platform_parser_preserves_row_with_omitted_trailing_empty_cell(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(intake, "EXPECTED_FEATURES", 2)
    soft = tmp_path / "GPL33963_family.soft"
    soft.write_text(
        "!platform_table_begin\n"
        "ID\tGene_Signature_Name\tSPOT_ID\n"
        "1\tTIS.IO360\tTIS.IO360\n"
        "2\tAPM.IO360\n"
        "!platform_table_end\n",
        encoding="utf-8",
    )

    rows = intake.parse_platform_soft(soft)

    assert len(rows) == 2
    assert rows[0]["SPOT_ID"] == "TIS.IO360"
    assert rows[1] == {
        "ID": "2",
        "Gene_Signature_Name": "APM.IO360",
        "SPOT_ID": "",
    }


def test_platform_parser_fails_closed_on_nonterminal_width_mismatch(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(intake, "EXPECTED_FEATURES", 2)
    soft = tmp_path / "GPL33963_family.soft"
    soft.write_text(
        "!platform_table_begin\n"
        "ID\tGene_Signature_Name\tSPOT_ID\n"
        "1\tTIS.IO360\tTIS.IO360\n"
        "2\n"
        "!platform_table_end\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"row 3: 1 fields"):
        intake.parse_platform_soft(soft)

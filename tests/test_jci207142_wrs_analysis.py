"""Tests for the JCI207142 exploratory toxicity-association reanalysis."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "analyze_jci207142_wrs.py"
SPEC = importlib.util.spec_from_file_location("analyze_jci207142_wrs", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def sample_rows() -> list[dict[str, object]]:
    rows = []
    for index in range(41):
        rows.append(
            {
                "study_id": "JCI207142",
                "dataset_id": "JCI207142-WRS",
                "source_record_index": index + 1,
                "cellforge_row_key": f"JCI207142-ROW-{index + 1:03d}",
                "plasma_wrs_post_infusion": float(index + 1),
                "crs_grade_source": min(4, index // 8),
                "icans_grade_source": 4 if index >= 34 else 0,
                "clinical_use": "false",
            }
        )
    return rows


def test_jci_wrs_analysis_is_reproducible_and_research_only() -> None:
    rows = sample_rows()
    first = MODULE.analyze_rows(rows, n_bootstrap=500, seed=7)
    second = MODULE.analyze_rows(rows, n_bootstrap=500, seed=7)

    assert first == second
    assert first["status"] == "PASS_EXPLORATORY_ASSOCIATION_ONLY"
    assert first["source_record_count"] == 41
    assert first["clinical_use"] is False
    assert first["independent_validation"] is False
    assert first["model_training_or_promotion"] == (
        "PROHIBITED_FROM_THIS_EXPLORATORY_REANALYSIS"
    )
    assert first["discrimination"]["any_ICANS_exploratory"]["positive_observations"] == 7
    assert first["correlations"]["CRS_grade"]["bootstrap_replicates_valid"] == 500


def test_jci_wrs_analysis_rejects_small_input() -> None:
    with pytest.raises(ValueError, match="Expected 41"):
        MODULE.analyze_rows(sample_rows()[:-1], n_bootstrap=500)


def test_jci_wrs_analysis_rejects_clinical_use_flag() -> None:
    rows = sample_rows()
    rows[0]["clinical_use"] = "true"
    with pytest.raises(ValueError, match="Clinical-use flags"):
        MODULE.analyze_rows(rows, n_bootstrap=500)


def test_jci_wrs_analysis_rejects_duplicate_technical_keys() -> None:
    rows = sample_rows()
    rows[1]["cellforge_row_key"] = rows[0]["cellforge_row_key"]
    with pytest.raises(ValueError, match="duplicate technical row key"):
        MODULE.analyze_rows(rows, n_bootstrap=500)


def test_jci_wrs_analysis_rejects_nonfinite_values() -> None:
    rows = sample_rows()
    rows[0]["plasma_wrs_post_infusion"] = float("nan")
    with pytest.raises(ValueError, match="Non-finite"):
        MODULE.analyze_rows(rows, n_bootstrap=500)

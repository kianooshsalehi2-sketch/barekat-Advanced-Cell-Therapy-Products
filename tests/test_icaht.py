"""Boundary and safety tests for the research-only T-ICAHT utility."""
from __future__ import annotations

import pandas as pd
import pytest

from barekat_cell_therapy.research.icaht import (
    ICAHTInputError,
    SOURCE_CODE_COMMIT,
    grade_icaht_longitudinal,
)


def grade(observations, *, pfs=120, unit="k/mcL"):
    meta = pd.DataFrame([{"record_id": "P1", "tt_pfs_d": pfs}])
    labs = pd.DataFrame(
        [
            {"record_id": "P1", "day_rel_car": day, "plt": value}
            for day, value in observations
        ],
        columns=["record_id", "day_rel_car", "plt"],
    )
    return grade_icaht_longitudinal(meta, labs, platelet_unit=unit).iloc[0]


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([(day, 45) for day in range(6)], 1),
        ([(day, 45) for day in range(7)], 2),
        ([(day, 18) for day in range(13)], 3),
        ([(day, 18) for day in range(14)], 4),
    ],
)
def test_early_threshold_duration_grades(values, expected):
    last_day = max(day for day, _ in values)
    anchored = [*values, (last_day + 1, 200)]
    assert grade(anchored).max_early_ticaht == expected


def test_early_gap_bridging_uses_six_day_limit():
    values = (
        [(day, 40) for day in range(3)]
        + [(day, 80) for day in range(3, 9)]
        + [(day, 40) for day in range(9, 15)]
        + [(15, 80)]
    )
    assert grade(values).max_early_ticaht == 2


def test_seven_day_internal_gap_is_not_bridged():
    values = (
        [(day, 40) for day in range(3)]
        + [(day, 80) for day in range(3, 10)]
        + [(day, 40) for day in range(10, 15)]
        + [(15, 80)]
    )
    assert grade(values).max_early_ticaht == 1


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([(31, 90), (50, 95)], 1),
        ([(31, 45), (50, 40)], 2),
        ([(31, 18), (42, 15)], 3),
        ([(31, 18), (45, 18)], 4),
    ],
)
def test_late_window_grades(values, expected):
    assert grade(values).max_late_ticaht == expected


def test_endpoint_mean_imputation_matches_pinned_r_code_for_early_window():
    # The source R code fills each internal missing day with the mean of the
    # nearest observed values; it does not draw a linear trajectory.
    result = grade([(0, 10), (14, 30), (37, 200)])
    assert result.max_early_ticaht == 4
    assert result.imputation_variant == (
        "mean_of_nearest_observed_values_per_missing_day"
    )
    assert result.source_code_commit == SOURCE_CODE_COMMIT


def test_endpoint_mean_imputation_matches_pinned_r_code_for_late_grade_four():
    result = grade([(31, 10), (46, 30), (100, 200)])
    assert result.max_late_ticaht == 4
    assert result.late_observation_count_after_censor == 3


def test_late_observation_gate_is_applied_after_censoring():
    # The source R README counts two rows in D31-D100 before censoring.
    # This implementation deliberately requires two usable rows by PFS.
    result = grade([(31, 10), (80, 10)], pfs=40)
    assert result.late_observation_count_before_censor == 2
    assert result.late_observation_count_after_censor == 1
    assert pd.isna(result.max_late_ticaht)
    assert result.late_status == "INSUFFICIENT_DATA_NEED_TWO_OBSERVATIONS_AFTER_CENSOR"
    assert "SAFETY DEVIATION" in " ".join(result.implementation_deviations)


def test_late_exact_threshold_values_follow_inclusive_public_r_code():
    assert grade([(31, 50), (100, 200), (32, 50)]).max_late_ticaht == 2
    assert grade([(31, 20), (100, 200), (32, 20)]).max_late_ticaht == 3


def test_early_window_is_censored_at_progression():
    result = grade([(day, 40) for day in range(8)], pfs=5)
    assert result.max_early_ticaht == 1
    assert result.late_status == "INSUFFICIENT_DATA_CENSORED_BEFORE_D31"
    assert not bool(result.overall_complete)


def test_late_single_measurement_after_censor_is_incomplete():
    result = grade([(31, 10)], pfs=120)
    assert pd.isna(result.max_late_ticaht)
    assert result.late_status == "INSUFFICIENT_DATA_NEED_TWO_OBSERVATIONS_AFTER_CENSOR"
    assert bool(result.requires_hematology_adjudication)


def test_late_grade_four_uses_endpoint_mean_for_internal_days_only():
    result = grade([(31, 18), (45, 18)])
    assert result.max_late_ticaht == 4


def test_edge_carry_forward_is_explicit_and_partial_components_stay_null():
    result = grade([(31, 10)])
    assert result.early_status == "COMPLETE_WITH_EDGE_CARRY_FORWARD"
    assert result.early_edge_carry_forward_days == 37
    assert pd.isna(result.max_late_ticaht)
    assert not bool(result.overall_complete)


def test_missing_windows_are_not_silently_zero():
    meta = pd.DataFrame([{"record_id": "P1", "tt_pfs_d": 120}])
    labs = pd.DataFrame(columns=["record_id", "day_rel_car", "plt"])
    result = grade_icaht_longitudinal(meta, labs).iloc[0]
    assert pd.isna(result.max_early_ticaht)
    assert pd.isna(result.max_late_ticaht)
    assert pd.isna(result.max_observed_grade)


def test_duplicate_patient_day_is_rejected():
    with pytest.raises(ICAHTInputError, match="Multiple platelet measurements"):
        grade([(0, 40), (0, 45)])


def test_non_integer_day_is_rejected():
    with pytest.raises(ICAHTInputError, match="integer day offsets"):
        grade([(0.5, 40), (1, 45)])


def test_unknown_patient_is_rejected():
    meta = pd.DataFrame([{"record_id": "P1", "tt_pfs_d": 120}])
    labs = pd.DataFrame([{"record_id": "P2", "day_rel_car": 1, "plt": 40}])
    with pytest.raises(ICAHTInputError, match="absent from df_meta"):
        grade_icaht_longitudinal(meta, labs)


def test_unknown_platelet_units_are_rejected():
    with pytest.raises(ICAHTInputError, match="standardized to k/mcL"):
        grade([(0, 40), (1, 45)], unit="10^9/L")


def test_negative_platelet_counts_are_rejected():
    with pytest.raises(ICAHTInputError, match="cannot be negative"):
        grade([(0, -1), (1, 45)])


def test_non_finite_values_are_rejected():
    with pytest.raises(ICAHTInputError, match="non-finite"):
        grade([(0, float("inf")), (1, 45)])


def test_every_result_marks_research_only_and_not_clinical():
    result = grade([(0, 45), (1, 45)])
    assert result.scope == "research_only"
    assert not bool(result.clinical_use)
    assert bool(result.article_definition_adjudicated) is False

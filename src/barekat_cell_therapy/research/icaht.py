"""Research-only T-ICAHT platelet grading using public Shouval Lab R rules.

This module follows the operational rules in the public GitHub README. The
published article's late-grade table and README/R implementation differ on
minimum observation count and threshold operators. The selected source-code
variant and discrepancy are exposed in every result. Not clinical software.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Final

import pandas as pd

PLATELET_UNIT: Final = "k/mcL"
EARLY_START: Final = 0
EARLY_END: Final = 37
LATE_START: Final = 31
LATE_END: Final = 100
MAX_SHORT_GAP: Final = 6
LATE_RULE_VARIANT: Final = (
    "shouval_public_readme_r_code_replication_not_article_adjudicated"
)
EARLY_RULE_VARIANT: Final = (
    "shouval_public_readme_days_0_37_inclusive_thresholds_gap_bridge_le_6"
)
ARTICLE_CODE_DISCREPANCIES: Final = [
    "The public README/R implementation evaluates early T-ICAHT over days 0-37; the published T-ICAHT table defines days 0-30.",
    "The public R implementation bridges internal gaps of up to 6 days; the article describes counting nonstable recovery periods shorter than 3 days.",
    "The public R implementation uses inclusive <=50 and <=20 thresholds; the published table uses strict <50 and <20 thresholds.",
    "The public R implementation requires at least two observations meeting late thresholds for grades 1-3; the article table lists >=1 qualifying day and its footnote separately requires >=2 laboratory tests or nontransient thrombocytopenia.",
    "The public early window (days 0-37) overlaps the late window (days 31-100); edge carry-forward may project a day 31-37 observation into the early period."
]


class ICAHTInputError(ValueError):
    """Raised when source data violate the documented input contract."""


def _numeric(
    values: pd.Series, name: str, *, allow_missing: bool = False
) -> pd.Series:
    result = pd.to_numeric(values, errors="coerce")
    invalid = values.notna() & result.isna()
    if invalid.any():
        raise ICAHTInputError(f"{name} contains non-numeric values")
    if not allow_missing and result.isna().any():
        raise ICAHTInputError(f"{name} contains missing values")
    if not result.dropna().map(math.isfinite).all():
        raise ICAHTInputError(f"{name} contains non-finite values")
    return result.astype(float)


def _validate(
    df_meta: pd.DataFrame,
    df_plt: pd.DataFrame,
    platelet_unit: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if platelet_unit != PLATELET_UNIT:
        raise ICAHTInputError(
            f"Platelet values must be standardized to {PLATELET_UNIT}"
        )
    required_meta = {"record_id", "tt_pfs_d"}
    required_plt = {"record_id", "plt", "day_rel_car"}
    if not required_meta.issubset(df_meta.columns):
        raise ICAHTInputError(
            f"df_meta missing columns: {sorted(required_meta - set(df_meta.columns))}"
        )
    if not required_plt.issubset(df_plt.columns):
        raise ICAHTInputError(
            f"df_plt missing columns: {sorted(required_plt - set(df_plt.columns))}"
        )

    meta = df_meta[["record_id", "tt_pfs_d"]].copy()
    labs = df_plt[["record_id", "plt", "day_rel_car"]].copy()
    meta["record_id"] = meta["record_id"].astype("string")
    labs["record_id"] = labs["record_id"].astype("string")
    if (
        meta["record_id"].isna().any()
        or meta["record_id"].str.strip().eq("").any()
        or meta["record_id"].duplicated().any()
    ):
        raise ICAHTInputError("df_meta.record_id must be present and unique")
    if labs["record_id"].isna().any() or labs["record_id"].str.strip().eq("").any():
        raise ICAHTInputError("df_plt.record_id cannot be missing")

    meta["tt_pfs_d"] = _numeric(meta["tt_pfs_d"], "tt_pfs_d")
    labs["plt"] = _numeric(labs["plt"], "plt", allow_missing=True)
    labs["day_rel_car"] = _numeric(labs["day_rel_car"], "day_rel_car")
    if (meta["tt_pfs_d"] < 0).any():
        raise ICAHTInputError("tt_pfs_d must be non-negative")
    if (labs["plt"].dropna() < 0).any():
        raise ICAHTInputError("Platelet values cannot be negative")
    if (labs["day_rel_car"] % 1 != 0).any():
        raise ICAHTInputError("day_rel_car must contain integer day offsets")
    unknown = set(labs["record_id"]).difference(meta["record_id"])
    if unknown:
        raise ICAHTInputError(
            "df_plt contains record_id values absent from df_meta"
        )
    if labs.duplicated(["record_id", "day_rel_car"]).any():
        raise ICAHTInputError(
            "Multiple platelet measurements exist for a patient/day; "
            "reconcile them before grading"
        )
    labs["day_rel_car"] = labs["day_rel_car"].astype(int)
    return meta, labs


def _bridge_short_gaps(
    flags: Iterable[bool], max_gap: int = MAX_SHORT_GAP
) -> list[bool]:
    values = [bool(value) for value in flags]
    merged = values.copy()
    index = 0
    while index < len(values):
        if values[index]:
            index += 1
            continue
        start = index
        while index < len(values) and not values[index]:
            index += 1
        gap = index - start
        before = start > 0 and values[start - 1]
        after = index < len(values) and values[index]
        if before and after and gap <= max_gap:
            merged[start:index] = [True] * gap
    return merged


def _longest_streak(flags: Iterable[bool]) -> int:
    best = current = 0
    for value in flags:
        current = current + 1 if value else 0
        best = max(best, current)
    return best


def _daily(
    labs: pd.DataFrame,
    start: int,
    end: int,
    pfs_day: float,
    *,
    carry_edges: bool,
) -> pd.Series:
    last_day = min(end, math.floor(pfs_day))
    if last_day < start:
        return pd.Series(dtype=float)
    days = pd.RangeIndex(start, last_day + 1, name="day_rel_car")
    selected = labs.loc[labs["day_rel_car"].between(start, last_day)]
    if selected.empty:
        return pd.Series(index=days, dtype=float)
    observed = selected.set_index("day_rel_car")["plt"].astype(float)
    daily = observed.reindex(days)
    if carry_edges:
        return daily.interpolate(method="linear", limit_direction="both")
    return daily.interpolate(method="linear", limit_area="inside")


def _grade_early(
    labs: pd.DataFrame, pfs_day: float
) -> tuple[int | None, str, int, int]:
    last_day = min(EARLY_END, math.floor(pfs_day))
    if last_day < EARLY_START:
        return None, "INSUFFICIENT_DATA_CENSORED_BEFORE_D0", 0, 0
    observed = labs.loc[
        labs["day_rel_car"].between(EARLY_START, last_day) & labs["plt"].notna()
    ]
    if observed.empty:
        return None, "INSUFFICIENT_DATA_NO_PLATELET_OBSERVATIONS_IN_D0_D37", 0, 0

    first_day = int(observed["day_rel_car"].min())
    final_observed_day = int(observed["day_rel_car"].max())
    edge_days = first_day + (last_day - final_observed_day)
    daily = _daily(
        labs, EARLY_START, EARLY_END, pfs_day, carry_edges=True
    ).dropna()
    if daily.empty:
        return None, "INSUFFICIENT_DATA_NO_INTERPOLATABLE_PLATELET_VALUES", 0, edge_days

    grades: list[int] = []
    for threshold, short_grade, long_grade, cutoff in (
        (50, 1, 2, 7),
        (20, 3, 4, 14),
    ):
        streak = _longest_streak(
            _bridge_short_gaps(daily.le(threshold).tolist())
        )
        grades.append(0 if streak == 0 else short_grade if streak < cutoff else long_grade)
    status = "COMPLETE_WITH_EDGE_CARRY_FORWARD" if edge_days else "COMPLETE"
    return max(grades), status, int(len(observed)), int(edge_days)


def _grade_late(
    labs: pd.DataFrame, pfs_day: float
) -> tuple[int | None, str, dict[str, int] | None]:
    last_day = min(LATE_END, math.floor(pfs_day))
    if last_day < LATE_START:
        return None, "INSUFFICIENT_DATA_CENSORED_BEFORE_D31", None
    observed = labs.loc[
        labs["day_rel_car"].between(LATE_START, last_day) & labs["plt"].notna()
    ]
    if len(observed) < 2:
        return None, "INSUFFICIENT_DATA_NEED_TWO_OBSERVATIONS_BY_PFS", None
    counts = {
        "platelet_le_20_observations": int(observed["plt"].le(20).sum()),
        "platelet_le_50_observations": int(observed["plt"].le(50).sum()),
        "platelet_le_100_observations": int(observed["plt"].le(100).sum()),
    }
    if counts["platelet_le_20_observations"] >= 2:
        low_grade = 3
    elif counts["platelet_le_50_observations"] >= 2:
        low_grade = 2
    elif counts["platelet_le_100_observations"] >= 2:
        low_grade = 1
    else:
        low_grade = 0
    daily = _daily(
        labs, LATE_START, LATE_END, pfs_day, carry_edges=False
    ).dropna()
    grade_four = 0
    if not daily.empty:
        low20 = _bridge_short_gaps(daily.le(20).tolist())
        grade_four = 4 if _longest_streak(low20) >= 14 else 0
    return max(low_grade, grade_four), "COMPLETE", counts


def grade_icaht_longitudinal(
    df_meta: pd.DataFrame,
    df_plt: pd.DataFrame,
    *,
    platelet_unit: str = PLATELET_UNIT,
) -> pd.DataFrame:
    """Return research-only early and late platelet-based T-ICAHT grades."""
    meta, labs = _validate(df_meta, df_plt, platelet_unit)
    results: list[dict[str, object]] = []
    for patient in meta.itertuples(index=False):
        patient_labs = labs.loc[labs["record_id"] == patient.record_id]
        early, early_status, early_n, edge_days = _grade_early(
            patient_labs, float(patient.tt_pfs_d)
        )
        late, late_status, late_counts = _grade_late(
            patient_labs, float(patient.tt_pfs_d)
        )
        present = [value for value in (early, late) if value is not None]
        results.append(
            {
                "record_id": patient.record_id,
                "max_early_ticaht": early,
                "early_status": early_status,
                "early_observation_count": early_n,
                "early_edge_carry_forward_days": edge_days,
                "max_late_ticaht": late,
                "late_status": late_status,
                "max_observed_grade": max(present) if present else None,
                "overall_complete": early is not None and late is not None,
                "late_observation_counts": late_counts,
                "early_rule_variant": EARLY_RULE_VARIANT,
                "late_rule_variant": LATE_RULE_VARIANT,
                "article_definition_adjudicated": False,
                "grading_specification": "public_r_code_replication_not_article_adjudicated",
                "early_window_days": [EARLY_START, EARLY_END],
                "late_window_days": [LATE_START, LATE_END],
                "max_internal_gap_bridged_days": MAX_SHORT_GAP,
                "algorithm_source": (
                    "https://github.com/Shouval-Lab/T-ICAHT-Grading"
                ),
                "article_code_discrepancies": ARTICLE_CODE_DISCREPANCIES,
                "requires_hematology_adjudication": True,
                "platelet_unit": PLATELET_UNIT,
                "scope": "research_only",
                "clinical_use": False,
            }
        )
    return pd.DataFrame(results)

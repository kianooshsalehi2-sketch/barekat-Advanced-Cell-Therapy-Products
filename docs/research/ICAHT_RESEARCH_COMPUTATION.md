# Research-only T-ICAHT platelet computation

## Scope and pinned source

`barekat_cell_therapy.research.icaht.grade_icaht_longitudinal` is a
**research-only implementation derived from the pinned Shouval Lab R-code
README** at commit `138280d674cf3bc518057daae2f464b5f397ef4f`. It is not a
medical device, diagnostic tool, clinical decision-support system, or
authorization to upload patient records to CellForge.

- Published T-ICAHT article: https://pmc.ncbi.nlm.nih.gov/articles/PMC12783514/
- Pinned public R-code README:
  https://raw.githubusercontent.com/Shouval-Lab/T-ICAHT-Grading/138280d674cf3bc518057daae2f464b5f397ef4f/README.md
- Source repository: https://github.com/Shouval-Lab/T-ICAHT-Grading

## Input contract

- `df_meta`: one de-identified `record_id` per patient and `tt_pfs_d` in
  infusion-relative days.
- `df_plt`: long-form `record_id`, platelet value `plt`, and integer
  `day_rel_car`.
- Platelets must already be standardized to `k/mcL` (numerically equivalent to
  `10^9/L`). The utility never guesses units or performs conversions.

## Implemented source-code rules

- **Early window (days 0-37):** the public README explicitly constructs a
  daily series from day 0 to day 37, explaining that the extension beyond day
  30 is intended to make grading between days 0 and 30 more robust. Values are
  censored at progression/follow-up. Missing days are filled with the arithmetic
  mean of the nearest preceding and following observed platelet values; leading
  and trailing gaps carry the nearest available observation. Internal gaps of
  no more than six days between low-platelet streaks are merged. A longest
  streak at `<=50 k/mcL` of 1-6 days gives grade 1 and at least 7 days gives
  grade 2. At `<=20 k/mcL`, 1-13 days gives grade 3 and at least 14 days gives
  grade 4.
- **Late window (days 31-100):** the public README requires at least two
  platelet observations in this interval. Grades 1-3 count raw observed values
  `<=100`, `<=50`, or `<=20 k/mcL`, requiring at least two values at the
  respective threshold. For grade 4, internal missing days receive the mean
  of their nearest observed neighbours, while leading/trailing days are not
  extrapolated; a `<=20 k/mcL` streak of at least 14 days gives grade 4.
- Missing grade components remain null, not zero. Partial maximums are exposed
  but `overall_complete=false` unless both early and late windows are complete.

## Deliberate safety deviations from public R code

1. The public README computes its preliminary late-window `num_obs >= 2`
   count over days 31-100 **before** applying `tt_pfs_d` censoring. This could
   allow post-progression observations to satisfy the eligibility gate even
   though those observations are subsequently excluded from grade calculation.
   CellForge applies the two-observation gate **after censoring**. Outputs expose
   both `late_observation_count_before_censor` and
   `late_observation_count_after_censor`.
2. The public R code drops a calendar day when more than one platelet reading
   exists on that day. CellForge rejects duplicate patient/day rows and
   requires explicit reconciliation instead of silently dropping them.

These deviations are safer for research data quality but mean the utility is
not numerically identical to the published source implementation in those
edge cases. Any source-concordance study must report them and compare the
author's original grade labels.

## Material article-versus-code differences

1. **Early observation window:** the article's grading table defines early
   T-ICAHT over days 0-30. The public README constructs days 0-37 and states
   that the extension is intended to make grading between days 0 and 30 more
   robust. Results can nevertheless be influenced by observations on days
   31-37.
2. **Recovery-gap rule:** the public R code merges internal gaps of up to six
   days between low-platelet streaks; the article text describes nonstable
   platelet recovery periods shorter than three days. These are not equivalent.
3. **Threshold operators:** the public R code uses inclusive `<=50` and
   `<=20`; the article's Table 1 prints strict `<50` and `<20`.
4. **Late qualifying observations:** the public R code requires at least two
   readings at or below each threshold for grades 1-3. The article table and
   footnote describe qualifying days and repeat-laboratory/nontransient
   criteria differently. The authoritative definition requires author and
   hematologist/statistician adjudication.

Every result includes the pinned source commit, early/late rule variants,
imputation variant, safety deviations, article/code differences,
`article_definition_adjudicated=false`, and
`requires_hematology_adjudication=true`. No clinical claim or model-promotion
inference may be made from software tests.

## Safeguards

- Duplicate patient/day observations, unsupported units, noninteger day offsets,
  negative/non-finite values and unknown patient identifiers are rejected.
- Late-window eligibility is evaluated only after progression/follow-up
  censoring so post-censor labs cannot satisfy the two-observation gate.
- No patient rows are exposed through a CellForge API or dashboard.
- Tests verify software behaviour and boundary cases, not clinical validity
  or concordance with a hematologist.

## Source-data request required before validation

CellForge registers the 2025 Rejeski et al. T-ICAHT study as the highest
priority controlled-access source: 744 adult patients across four centers in
the core development cohort and three external cohorts totaling 599 patients
(Sheba NHL 135; BCMA-MM 191; adult/pediatric B-ALL 273). The article states
that supporting data are available on reasonable request from corresponding
author Roni Shouval, subject to institutional and ethical approvals.

A request checklist and frozen validation protocol are maintained in
`docs/research/T_ICAHT_DATA_ACCESS_AND_VALIDATION_PLAN.md`. Until data are
received and approvals verified, CellForge has no patient-level T-ICAHT
validation evidence.

Do not enable PHI or clinical workflows on the strength of these tests.

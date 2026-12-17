# Research-only T-ICAHT platelet computation

## Scope and implementation status

`barekat_cell_therapy.research.icaht.grade_icaht_longitudinal` is a
**research-only replication of the public Shouval Lab R-code README**, not an
adjudicated implementation of the published Blood article's Table 1. It is not
a medical device, diagnostic tool, clinical decision-support system, or
authorization to upload patient records to CellForge.

Sources:
- Published T-ICAHT article: https://pmc.ncbi.nlm.nih.gov/articles/PMC12783514/
- Public R implementation: https://github.com/Shouval-Lab/T-ICAHT-Grading

## Input contract

- `df_meta`: one de-identified `record_id` per patient and `tt_pfs_d` in
  infusion-relative days.
- `df_plt`: long-form `record_id`, platelet value `plt`, and integer
  `day_rel_car`.
- Platelets must already be standardized to `k/mcL` (numerically equivalent to
  `10^9/L`). The utility never guesses units or performs conversions.

## Implemented public R-code variant

- **Early window (days 0-37):** daily values are linearly interpolated and
  leading/trailing gaps are carried from the nearest observation. The series
  is censored at progression/follow-up. Internal gaps of no more than six days
  between low-platelet streaks are merged. A longest streak at `<=50 k/mcL`
  of 1-6 days gives grade 1 and at least 7 days gives grade 2. At `<=20 k/mcL`,
  1-13 days gives grade 3 and at least 14 days gives grade 4.
- **Late window (days 31-100):** the public R code requires at least two
  observed platelet values before the progression/follow-up censor. For grades
  1-3 it counts observed values `<=100`, `<=50`, or `<=20 k/mcL`; at least
  two values below the respective threshold are required. For grade 4, internal
  missing days are interpolated but leading/trailing days are not extrapolated;
  a `<=20 k/mcL` streak of at least 14 days gives grade 4.
- Early and late grades are returned independently. Missing components remain
  null, not zero. Partial maximums are clearly identified.

## Material differences from the published article

The source-code replication is **not interchangeable** with the published
grading-table specification. The following differences are material and remain
unresolved pending source-author/hematologist adjudication:

1. **Early observation window:** the public README/R code evaluates days 0-37;
   the article's Table 1 defines early T-ICAHT over days 0-30.
2. **Recovery-gap rule:** the public R code merges internal gaps of up to six
   days between low-platelet streaks; the article text describes counting
   nonstable platelet recovery periods shorter than three days. These rules
   are not equivalent.
3. **Threshold operators:** the public R code uses inclusive `<=50` and
   `<=20`; the article's Table 1 prints strict `<50` and `<20`.
4. **Late qualifying observations:** the public R code requires at least two
   readings meeting each `<=100`, `<=50`, or `<=20` threshold for grades
   1-3. The article table lists at least one qualifying day for grades 1-3,
   while a footnote separately requires two or more laboratory tests or
   nontransient thrombocytopenia. A clinician/statistician must reconcile the
   footnote with the table before selecting an authoritative implementation.
5. **Overlapping windows:** the public early window (0-37) overlaps the late
   window (31-100). A day 31-37 observation can be carried backward by the
   early edge-fill rule. The output exposes the number of carried days and
   requires review; it does not conceal this behavior.

Each result includes `early_rule_variant`, `late_rule_variant`,
`grading_specification`, `article_definition_adjudicated=false`, the full
discrepancy list, and `requires_hematology_adjudication=true`. No clinical
claim or model-promotion inference may be made from software tests.

## Safeguards and deviations

1. Duplicate patient/day observations are rejected and require explicit
   reconciliation.
2. Late-window eligibility is evaluated after censoring so post-progression
   results cannot satisfy the observation gate.
3. Unsupported platelet units, duplicate same-day readings, noninteger day
   offsets, negative values, non-finite values and unknown patient identifiers
   are rejected.
4. Missing components stay null instead of being silently assigned grade zero.
5. Edge-carry behavior is exposed with a count of the days carried.
6. Unit tests verify code behavior and safety boundaries, not clinical validity
   or concordance with independent hematologist adjudication.

## Source-data request required before validation

CellForge now registers the 2025 Rejeski et al. T-ICAHT study as the highest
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

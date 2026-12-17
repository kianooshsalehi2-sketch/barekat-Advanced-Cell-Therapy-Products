# Research-only T-ICAHT platelet computation

## Scope and source

The utility barekat_cell_therapy.research.icaht.grade_icaht_longitudinal
executes the operational rules in the public Shouval Lab R-code README. It is
not a medical device, diagnostic tool, clinical decision-support system, or
authorization to upload patient records to CellForge.

Source implementation: https://github.com/Shouval-Lab/T-ICAHT-Grading

The source input contract is:

- df_meta: one de-identified record_id per patient and tt_pfs_d in
  infusion-relative days.
- df_plt: long-form record_id, platelet value plt, and integer day_rel_car.
- Platelets must already be standardized to k/mcL; the utility never guesses
  or converts units.

## Implemented public-README rules

- Early window (days 0-37): daily values are linearly interpolated and
  leading/trailing gaps are carried from the nearest observation. The series
  is censored at progression/follow-up. Internal gaps of no more than six days
  between low-platelet streaks are merged. A longest streak at <=50 k/mcL
  of 1-6 days gives grade 1 and at least 7 days gives grade 2. At <=20 k/mcL,
  1-13 days gives grade 3 and at least 14 days gives grade 4.
- Late window (days 31-100): the public README/R code requires at least two
  observed platelet values before the progression/follow-up censor. For grades
  1-3 it counts observed values <=100, <=50, or <=20 k/mcL; at least two
  values below the respective threshold are required. For grade 4, internal
  missing days are interpolated but leading/trailing days are not extrapolated;
  a <=20 k/mcL streak of at least 14 days gives grade 4.
- Early and late grades are returned independently. Missing components remain
  null, not zero. Partial maximums are clearly identified.

## Unresolved article-versus-code discrepancy

The published T-ICAHT article's grading table appears to use one or more
qualifying platelet observations for late grades 1, 2 and 3, whereas the public
README/R implementation requires at least two observations in the late
window and at least two values meeting each lower-grade threshold. The article
table also prints strict <50 and <20 thresholds, while the public R code uses
inclusive <=50 and <=20 operators. The source-code variant is reported in
each result row as
shouval_public_readme_two_observation_inclusive_thresholds. A hematologist
must adjudicate which definition is intended before any analysis is interpreted.

The early 0-37-day range overlaps the late 31-100-day range. Consequently, a
single platelet reading first seen on day 31-37 can be carried backward over
the early window by the public implementation. The result flags edge carry
forward and reports its day count; this must be reviewed, not concealed.

## Safeguards and deviations

1. Duplicate patient/day observations are rejected and require explicit
   reconciliation.
2. Late-window eligibility is evaluated after censoring so post-progression
   results cannot satisfy the observation gate.
3. Results include the chosen rule variant, source link, code/table
   discrepancies, and a mandatory hematology-adjudication flag.
4. The tests verify software boundaries, not clinical validity or concordance
   with an independent hematologist's adjudication.

Before use on any cohort, compare against the original R implementation on
approved de-identified data and document the selected grading definition,
units, same-day repeat policy, transfusion handling, and missingness policy.
Do not enable PHI or clinical workflows on the strength of these tests.

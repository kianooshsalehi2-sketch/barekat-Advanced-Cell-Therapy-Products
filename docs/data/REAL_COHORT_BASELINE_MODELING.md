# Real-cohort baseline modeling

This stage trains two distinct exploratory response-classification baselines from
the model-ready GEO artifacts. It does not replace or register the existing CAR-T
design predictor.

## Assays and partitions

- **GSE325315 cfRNA:** 60,708 features across 91 patient samples. The model is
  fitted on 39 training patients; 17 patients are used for internal validation;
  Cohort 3 (35 patients) remains held out as a study-reported validation cohort.
  Cohort 3 is part of the same GEO study and is not an independent external study.
- **GSE267097 scRNA-seq:** 33,694 gene-expression features after patient-level
  pseudobulk aggregation across 57 treated patients. The model is fitted on
  41 patients, with 8 internal-validation and 8 held-out-test patients. The
  held-out test is a small internal split, not an independent cohort.

The cfRNA and scRNA-seq matrices are never concatenated or treated as a shared
feature space.

## Modeling method

For each assay independently:

1. Validate matrix/manifest identifiers, unique patient rows, response labels
   and split names before fitting.
2. Fit a logistic-regression pipeline with zero-variance filtering, univariate
   feature selection, standardization and class weighting.
3. Select the number of features and regularization strength using 3-fold
   stratified cross-validation on the training partition only. Every fitted
   preprocessing step is inside the CV pipeline, preventing feature-selection
   or scaling leakage.
4. Refit the selected pipeline on the full training partition.
5. Evaluate internal-validation and held-out partitions once, using a fixed
   probability threshold of 0.5. Compare against a training-prevalence
   `DummyClassifier` baseline.
6. Save candidate models and aggregate metrics as a GitHub Actions artifact.
   Patient-level prediction rows and pseudonymous identifiers are not emitted
   by this modeling report.

Reported metrics include ROC AUC, average precision, balanced accuracy,
sensitivity/specificity with Wilson 95% intervals, confusion matrices, Brier
score and Brier skill relative to the training-prevalence baseline. No
post-hoc probability calibration or test-threshold tuning is performed.

## Reproduced exploratory results

The local run on the model-ready artifact from preprocessing run
`50096393055` produced:

| Cohort / split | Patients (R / NR) | ROC AUC | Balanced accuracy | Brier | Brier skill vs prevalence |
|---|---:|---:|---:|---:|---:|
| GSE325315 training inner CV | 39 (27 / 12) | 0.481 | — | — | — |
| GSE325315 internal validation | 17 (12 / 5) | 0.450 | 0.475 | 0.357 | -0.718 |
| GSE325315 Cohort 3 holdout | 35 (25 / 10) | 0.488 | 0.470 | 0.400 | -0.957 |
| GSE267097 training inner CV | 41 (30 / 11) | 0.544 | — | — | — |
| GSE267097 internal validation | 8 (6 / 2) | 0.250 | 0.417 | 0.232 | -0.237 |
| GSE267097 held-out test | 8 (6 / 2) | 0.667 | 0.583 | 0.239 | -0.273 |

Interpretation:

- The cfRNA baseline did not demonstrate discrimination: held-out ROC AUC
  was close to 0.5, and its Brier scores were worse than the prevalence-only
  baseline.
- The scRNA-seq held-out AUC is based on only 8 patients, including 2
  non-responders; its internal-validation AUC is 0.25 and its Brier skill is
  negative on both evaluation splits. This is not sufficient evidence of
  predictive validity.
- These results are a negative/insufficient baseline finding, not a successful
  validated CAR-T response predictor. More complex modeling must not be used
  to repeatedly tune against these small holdouts.

## Release gate

**NO-GO for production or clinical use.** Candidate models are stored only in
the experiment artifact. The existing production model, model registry and
patient-facing prediction API are not modified.

Before any stronger claim, the project needs a prespecified modeling protocol,
larger and genuinely independent patient cohorts, product/site-stratified
validation with adequate subgroup sizes, calibration and confidence intervals,
license/governance review, and prospective or otherwise appropriate biological
validation. These steps are not established by baseline modeling and do not
automatically imply TRL-5 clinical validation.

## Reproduction

The GitHub workflow `.github/workflows/train-real-cohort-models.yml` downloads
a completed model-ready preprocessing artifact and runs:

```bash
python scripts/train_real_cohort_models.py \
  --input-root model-ready-input \
  --output-root real-cohort-model-output
pytest tests/test_real_cohort_models.py -q
```

The generated artifact contains two independent candidate model bundles,
per-cohort JSON evaluation files, and a top-level Markdown/JSON report. Artifacts
are retained for 14 days and are not committed into the public source tree.

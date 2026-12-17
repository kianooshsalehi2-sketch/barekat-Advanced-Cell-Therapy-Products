# Data integrity, leakage and cohort independence audit

**Assessment date:** 2026-12-17  
**Scope:** CellForge v2 response-model development pipeline and the separate PBMC research baseline.

## Summary

The response-model training path enforces one record per patient, validated binary labels, finite pre-treatment inputs, supported CAR product names, and a patient-grouped stratified holdout. The model feature list is an explicit allowlist. Outcome, response-probability, toxicity and longitudinal post-treatment columns are not eligible predictors.

The response estimator contains its scaler inside the scikit-learn pipeline. Evaluation uses patient-grouped stratified cross-validation. Preprocessing parameters are fitted on each training fold rather than on the full dataset before splitting.

## Findings and controls

| Audit area | Finding / control | Status |
|---|---|---|
| Training/test separation | StratifiedGroupKFold grouped by Patient_ID; overlap asserted to be zero | Automated |
| Repeated patient records | Duplicate/blank patient identifiers rejected before training | Automated |
| Label integrity | Only non-missing binary Treatment_Response values 0/1 accepted | Automated |
| Feature integrity | Antigen expression 0-100, HLA copy counts 0/1/2, supported CAR product labels | Automated |
| Target leakage | Predictor allowlist excludes response labels/probability, CRS grade, neurological toxicity and longitudinal response columns | Automated |
| Preprocessing leakage | StandardScaler stays within estimator pipeline; evaluation folds grouped by patient | Automated |
| Cross-study independence | Exact identifier collisions can be measured, but canonical cross-study identity reconciliation is unavailable in public aliases | Open limitation |
| Real validation of v2 | No external cohort with the same pre-treatment HLA/tumor-antigen schema has been evaluated | Not available |
| Synthetic-data bias | M1-M6 use a simulator whose label-generation mechanism is known to model developers; results measure software/simulator consistency only | Explicit limitation |

## Data-source and cohort interpretation

The response predictor v2 uses synthetic patient data with pre-treatment tumor-antigen expression, selected HLA features and CAR product information. The simulator samples response labels from a probability function computed from the same simulated features. Synthetic patient identifiers now include the generator seed to prevent accidental ID reuse across simulator partitions. Different seeds or shifted covariate settings still do not create independent biological evidence. AUC, calibration and robustness scores from these simulations cannot be interpreted as clinical performance.

The GSE267097 / Haradhvala analysis is a separate PBMC immune-cell-composition research baseline. It has a different feature schema from v2 and cannot validate the HLA/antigen predictor. The primary-cohort analysis uses nested patient-grouped cross-validation, with imputation, scaling and feature selection inside the inner training pipeline. External Haradhvala predictions are generated only after fitting on the primary cohort. Public sample aliases do not provide a shared canonical patient key, so source-level cross-study de-duplication cannot be proven from the staged tables. The report therefore does not claim a fully verified cross-study identity audit.

## Model lifecycle correction

A v2 artifact trained on synthetic or provenance-unknown data is marked research_only; a model trained on declared real research data is a candidate. Training cannot promote a model to production without a separate independent_validation_passed=true gate. The repository registry now has no production version. The model file remains available for development, Docker smoke tests and research workflows, but its registry status does not imply a clinically or biologically validated predictor.

## Reproduction

\`\`\`bash
python scripts/audit_training_data.py --patients 1000 --seed 42 --out-dir data-integrity-evidence
pytest tests/test_data_integrity.py -v
python scripts/validate_real_immune_cohort.py --out-dir real-cohort-evidence
\`\`\`

The CI workflow runs the automated audit and publishes its JSON/Markdown report as an artifact. Do not use the predictor for treatment decisions.

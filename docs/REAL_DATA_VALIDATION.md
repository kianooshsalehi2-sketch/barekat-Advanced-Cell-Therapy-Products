# Real-cohort research validation (research-only)

**Generated evidence:** GitHub Actions run 49985938285  
**Script:** `scripts/validate_real_immune_cohort.py`  
**Scope:** separate PBMC immune-cell-composition response baseline. This is not a validation of CellForge v2.

## Cohorts and processing

### Primary cohort

- Study accession: GSE267097.
- Source table: author-derived `250126_Features_for_model.csv` in `AmitLab/CAR_T`.
- The source notebook excludes six low-quality samples (Poc-6 through Poc-11).
- One additional sample is removed by complete-case filtering.
- Analysis set: 51 patient-level records, 37 responders and 14 non-responders.
- Feature table: 26 numerical immune-cell abundance / derived features.

The primary-cohort performance estimate uses nested, stratified, patient-level five-fold cross-validation. All imputation, scaling, feature selection and model tuning occur inside the training folds.

### External cohort

- Cohort: Haradhvala PBMC baseline external cohort as assembled in the authors' CAR-T research repository.
- Analysis set: 20 unique baseline patient records; 10 responders and 10 non-responders.
- Feature inputs are harmonized from the cell-type abundance, cell-group abundance and myeloid pathway-score tables.
- Product labels are retained as metadata for cohort description, not predictors.
- An external prediction is produced only after model fitting and tuning on the primary cohort.

The source repository's notebook explicitly treats this Haradhvala material as a hard external test. Its patient aliases use a separate namespace; an independent source-level patient identity reconciliation was not available, so the report does not claim a formal cross-study de-duplication audit.

## Results

| Feature configuration | Primary nested CV AUC | Haradhvala external AUC | Stratified bootstrap 95% CI |
|---|---:|---:|---:|
| Cell frequencies only | 0.5560 | 0.5300 | 0.2600–0.8000 |
| Cell frequencies + TNF/NF-κB CD16-monocyte pathway | 0.8012 | 0.7000 | 0.4400–0.9200 |

The second configuration has a higher point estimate on this 20-patient external sample, but its confidence interval is wide and includes materially weaker performance. Both configurations are exploratory; neither supports clinical use.

## Why this does not validate CellForge v2

CellForge v2 is currently trained on a synthetic feature schema built around tumor antigen-expression values, CAR efficacy and selected HLA features. The real cohorts above instead contain PBMC immune-cell abundance and pathway-score features. These are biologically related but are not interchangeable measurements.

Consequently:

- this is a real-cohort external evaluation of a separate, assay-matched research baseline;
- it does not demonstrate external performance of the v2 HLA/antigen predictor;
- it does not validate the product's CRS, ICANS or ICAHT outputs;
- it does not establish clinical utility or support treatment decisions.

A direct independent validation of CellForge v2 requires a patient-level cohort with compatible pre-treatment HLA and tumor-antigen features, treatment/product metadata, and reconciled response labels. Until that is secured, v2's M1–M6 results remain synthetic-cohort engineering evidence.

## Provenance and reproducibility

The workflow downloads four source CSVs from the authors' public `AmitLab/CAR_T` GitHub repository at runtime into a temporary directory, calculates SHA-256 for each input, and includes the source URL, byte count and hash in `real_cohort_report.json`. Raw cohort files are not committed into this product repository. No explicit data redistribution license was present in the source repository root at review time; therefore this repository stores the validation code and derived evidence, not copies of the input cohort files.

Re-run:

```bash
python scripts/validate_real_immune_cohort.py --out-dir real-cohort-evidence
```

The CI artifact for run 49985938285 is available at:

https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49985938285/artifacts/17083794848

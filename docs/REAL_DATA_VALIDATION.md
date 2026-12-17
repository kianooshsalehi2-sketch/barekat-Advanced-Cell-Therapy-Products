# Real-cohort research validation (research-only)

**Generated evidence:** GitHub Actions run 50008438060  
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

The primary-cohort performance estimate uses nested, stratified, patient-grouped five-fold cross-validation. The same patient grouping is passed to outer evaluation and inner GridSearchCV tuning; imputation, scaling and feature selection are fitted only within each training fold.

### External cohort

- Cohort: Haradhvala PBMC baseline external cohort as assembled in the authors' CAR-T research repository.
- Analysis set: 20 unique baseline patient records; 10 responders and 10 non-responders.
- Feature inputs are harmonized from the cell-type abundance, cell-group abundance and myeloid pathway-score tables.
- Product labels are retained as metadata for cohort description, not predictors.
- An external prediction is produced only after model fitting and tuning on the primary cohort.

The source repository's notebook explicitly treats this Haradhvala material as a hard external test. Its patient aliases use a separate namespace; independent source-level canonical patient identity reconciliation was not available. The analysis reports exact identifier collisions but does not claim a complete cross-study de-duplication audit.

## Results

| Feature configuration | Primary nested CV AUC | Haradhvala external AUC | Stratified bootstrap 95% CI |
|---|---:|---:|---:|
| Cell frequencies only | 0.5058 | 0.3400 | 0.1000–0.6100 |
| Cell frequencies + TNF/NF-κB CD16-monocyte pathway | 0.7239 | 0.7300 | 0.4800–0.9400 |

With patient-grouped nested tuning, the pathway-augmented configuration has the higher point estimate on this 20-patient external sample, but its confidence interval remains wide. Both configurations are exploratory; neither supports clinical use.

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

## Additional public CAR-T response cohort identified for follow-up

GEO GSE153670 contains 27 pre-infusion bone-marrow bulk RNA-seq samples from relapsed/refractory B-ALL patients treated with CD19 CAR-T. The sample titles provide 19 CR and 8 NR labels. GEO provides a normalized expression matrix (approximately 2.9 MB); the submitter does not provide raw reads because of patient-privacy restrictions. This is a separate B-ALL/tumor-bone-marrow cohort and is not pooled with the DLBCL PBMC cohorts above.

This cohort is registered in `data/real/candidate_studies.json` as `public_processed_matrix_identified_download_and_gene_sample_audit_pending`. It is not yet a completed evaluation by this product: the workbook's gene/sample layout, normalization, gene identifiers, patient uniqueness and feature availability must be audited before analysis. Its gene expression measurements cannot be treated as direct HLA genotype or surface CD19 antigen density, and therefore cannot directly validate CellForge v2.

A separate 2026 paper (Wang et al., *Cancer Medicine*, DOI 10.1002/cam4.72395) used 15 in-house discovery patients (8 good, 7 poor responders) and reported an external AUC of 0.592 (95% CI 0.356-0.828) on GSE153670 for its own seven-gene transcriptomic score. This is a published reference benchmark for that distinct signature, not a result produced by CellForge.

Sources:
- GEO record: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE153670
- BioProject: https://www.ncbi.nlm.nih.gov/bioproject/PRJNA643584
- Earlier cohort publication: https://doi.org/10.1038/s41598-022-06830-3
- 2026 external benchmark publication: https://doi.org/10.1002/cam4.72395

The research artifact for run 50008438060 is available at:

https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50008438060/artifacts/17093973585

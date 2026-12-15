# GSE325315 cfRNA response baseline — CellForge research track

**Scope:** research-only analysis of public, de-identified pre-infusion plasma cfRNA counts in LBCL treated with axi-cel.  
**Primary source:** Loy et al., *Cell-free RNA signatures derived from the tumor microenvironment predict outcomes of CAR T therapy in large B cell lymphoma*, Cell Reports Medicine, published 2026-11-18, DOI: [10.1016/j.xcrm.2026.103176](https://doi.org/10.1016/j.xcrm.2026.103176).  
**GEO accession:** [GSE325315](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315).

This workflow is a separate, versioned modality path. It does not map cfRNA count features to the legacy synthetic CAR_Type/HLA/antigen contract and does not replace the GSE267097 PBMC baseline.

## Source design and endpoint

The paper reports 91 patients across three cohorts: Cohort 1 (28), Cohort 2 (28), and Cohort 3 (35). Cohort 1 samples were collected near leukapheresis; Cohorts 2 and 3 were collected before lymphodepletion. The paper defines responders as patients with partial or complete response by PET at one year after infusion, or at the latest available follow-up for patients with less than one year of follow-up.

The public GEO sample annotations provide 64 R and 27 NR labels. They do not provide individual follow-up duration, dates of last contact, progression/death events, or patient-level censoring status. CellForge preserves the study-provided binary label and does not reconstruct, impute, or treat the missing follow-up values as event-free survival. No time-to-event model is fit.

## Patient/sample reconciliation

The new training script creates GSE325315_patient_manifest.csv by requiring agreement among:

1. the matrix library column (matrix_sample_id);
2. the public GEO accession (geo_accession);
3. the pseudonymous subject alias in Sample_title;
4. the Library name alias in Sample_description;
5. the corresponding Sample_geo_accession, title, and description in the Series Matrix extract.

The strict study-design checks require 91 unique subject aliases, 91 unique libraries, 91 unique GSM accessions, exact mapping-to-metadata set equality, and the published cohort-size and GEO response-label totals. The subject alias is a public pseudonym, not a direct-identifier linkage or medical-record reconciliation.

The manifest records the cohort timepoint, study-provided response label, endpoint definition, and explicit missingness for individual follow-up and censoring. It is not a patient clinical record.

## CellForge evaluation design

- Discovery/model-selection data: Cohort 1 + Cohort 2 (56 participants; labels are checked from the source mapping).
- Locked holdout: Cohort 3 (35 participants).
- Cohort 3 is excluded from all feature selection and hyperparameter tuning.
- The holdout is a patient-independent cohort split from the same institution (Dana-Farber Cancer Institute), not a multi-site external validation.
- The source article used Cohort 3 for independent validation of differential-abundance findings. CellForge's classifier experiment is a separate analysis. Published AUC values are never copied into CellForge results.

The pipeline reads non-negative integer raw gene counts, checks exact count-matrix sample-set equality, fits TMM normalization references inside each training fold, converts to log2 CPM, filters constant features, selects up to 1,000 features inside the inner folds, and trains an L1-regularized logistic-regression model. Hyperparameter selection uses five-fold stratified CV on Cohorts 1 and 2 only. The model is refit on the full discovery set and evaluated once on Cohort 3.

The report includes ROC-AUC with a stratified patient-bootstrap interval, average precision, accuracy, balanced accuracy, sensitivity, specificity, Brier score, confusion matrix, selected feature IDs, model-selection metadata, and source-file SHA-256 values.

## Reproduce

    make fetch-gse325315
    make train-gse325315-cfrna

The CI workflow runs the downloader and baseline in sequence. It stores:
- GSE325315_patient_manifest.csv
- GSE325315_patient_reconciliation_report.json
- GSE325315_cfRNA_baseline_report.json

These generated, provenance-linked reports are added to the cohort registry. An optional --save-model flag saves a research-only candidate artifact; the default CI path does not save or promote a model.

## API exposure

The aggregate result is exposed through:

    GET /api/v1/ml/research/cohorts/GSE325315/validation

The endpoint returns aggregate metrics, split metadata and provenance hashes only. It never returns per-patient predictions or patient-level rows. It explicitly reports clinical_use=false and production_promotion=blocked.

## Limitations and release gates

1. The source study is single-institution and modest in size (91 participants). A Cohort-3 holdout is stronger than random mixing across all samples, but it does not demonstrate transportability to other hospitals or clinical workflows.
2. Individual follow-up duration and censoring are not in the public GEO sample metadata. This blocks survival analysis and detailed time-to-event endpoint auditing.
3. The study's public R/NR labels are preserved; CellForge does not claim independent access to the source medical records or PET images.
4. The paper's own predictive-model results use a separate Monte Carlo cross-validation analysis. CellForge's holdout scores must be computed from its own pipeline and never reported as a replication of the publication.
5. The model remains research-only. No clinical use, treatment recommendation, patient selection, or autonomous therapy decision is authorized.
6. One model track does not validate the remaining CRS, ICANS, ICAHT, CAR design, or manufacturing workflow modules.

A successful CI run proves this pipeline is reproducible in the tested software environment. It does not alone establish product-level TRL 5. The target module still needs review of pre-specified acceptance criteria, independent scientific review, deployment in a relevant research environment and end-to-end application evidence.

# GSE325315 cfRNA response baseline — CellForge research track

**Scope:** research-only analysis of public, de-identified pre-infusion plasma cfRNA counts in LBCL treated with axi-cel.  
**Primary source:** Loy et al., *Cell-free RNA signatures derived from the tumor microenvironment predict outcomes of CAR T therapy in large B cell lymphoma*, Cell Reports Medicine, published 2026-03-18, DOI: [10.1016/j.xcrm.2026.103176](https://doi.org/10.1016/j.xcrm.2026.103176).  
**GEO accession:** [GSE325315](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315).

This workflow is a separate, versioned modality path. It does not map cfRNA count features to the legacy synthetic CAR_Type/HLA/antigen contract and does not replace the GSE267097 PBMC baseline.

## Source design and endpoint

The paper reports 91 patients across three cohorts: Cohort 1 (28), Cohort 2 (28), and Cohort 3 (35). Cohort 1 samples were collected near leukapheresis; Cohorts 2 and 3 were collected before lymphodepletion. The paper defines responders as patients with partial or complete response by PET at one year after infusion, or at the latest available follow-up for patients with less than one year of follow-up.

The public GEO sample annotations provide 64 R and 27 NR labels. The authors' official code repository is pinned in CellForge to commit `d77d13bd58171b93383536d457bae50777a0755e`; it publishes `data/metadata/sample_metadata.tsv` and `data/counts/counts_norm_cart_paper.tsv.gz`. The normalized matrix passes the authors-compatible pandas TSV audit with all 91 of 91 metadata sample IDs and finite numeric values; the earlier strict row-width parser did not reproduce the authors' pandas parsing semantics and its apparent missing-sample result was a parser artifact. This supplement contains 91 unique sample records, `pfs_event`, `pfs_time_fu_days`, `last_fu_days`, `days_to_death`, `pfs_days`, `km_include`, and `in_12mo_cohort`. It reports 34 PFS events and 57 non-events; 85 records are in the 12-month sensitivity cohort. CellForge joins this file to matrix libraries and preserves the source fields. It does not yet fit a survival model.

## Patient/sample reconciliation

The new training script creates GSE325315_patient_manifest.csv by requiring agreement among:

1. the matrix library column (matrix_sample_id);
2. the public GEO accession (geo_accession);
3. the pseudonymous subject alias in Sample_title;
4. the Library name alias in Sample_description;
5. the corresponding Sample_geo_accession, title, and description in the Series Matrix extract.

The strict study-design checks require 91 unique subject aliases, 91 unique libraries, 91 unique GSM accessions, exact mapping-to-metadata set equality, and the published cohort-size and GEO response-label totals. The subject alias is a public pseudonym, not a direct-identifier linkage or medical-record reconciliation.

The manifest records the cohort timepoint, GEO response label, author-supplement PFS/follow-up fields, and source hashes. The author `sample_id` values carry the exact terminal `_bp150x150` assay suffix; CellForge removes only that suffix and verifies a unique one-to-one mapping to the GEO matrix library IDs, preserving the original author ID in the manifest. The authors' `response` field agrees with GEO R/NR labels for all 91 records and is the response target used by their official modeling loader. A separate `response_pd_new` field is `UNK` for exactly four Cohort-3 records (`car_t_cfrna_364`, `car_t_cfrna_386`, `car_t_cfrna_363`, `car_t_cfrna_377`). All four retain primary `response=R`, have `pfs_event=0`, `pfs_days=NA`, `km_include=FALSE`, `in_12mo_cohort=FALSE`, and `pfs_time_fu_days` of 113, 28, 120, and 99 days respectively. The fields are not interchangeable: CellForge preserves both response labels and the follow-up exclusions without recoding either. The source's `km_include` and `in_12mo_cohort` flags also have distinct membership: `car_t_cfrna_382` and `car_t_cfrna_352` are excluded from KM (`km_include=FALSE`) but remain in the 12-month cohort; `car_t_cfrna_373` and `car_t_cfrna_228` remain KM-included but are outside the 12-month cohort. Each flag has six FALSE records; do not derive one from the other. The official overview notebook states that `pfs_time_km_days` caps censored records at 500 days for a 400-day plot window, so CellForge does not treat that field as exact follow-up time. No survival model is fit until the endpoint/time semantics and analysis plan are separately reviewed.

## CellForge evaluation design

- Discovery/model-selection data: Cohort 1 + Cohort 2 (56 participants; labels are checked from the source mapping).
- Locked holdout: Cohort 3 (35 participants).
- Cohort 3 is excluded from all feature selection and hyperparameter tuning.
- The holdout is a patient-independent cohort split from the same institution (Dana-Farber Cancer Institute), not a multi-site external validation.
- The source article used Cohort 3 for independent validation of differential-abundance findings. CellForge's classifier experiment is a separate analysis. Published AUC values are never copied into CellForge results.

The model uses the complete 91-sample raw GEO count matrix. TMM effective-library-size normalization and log2-CPM transformation are fitted inside each training fold. A nonzero-count prevalence filter (>0.25 in at least 25% of training samples), variance filtering and ANOVA top-1,000 feature selection are also fitted inside the pipeline. The classifier is balanced L1 logistic regression (`liblinear`); C is tuned using 5-fold × 5-repeat stratified CV on Cohorts 1+2 only. The authors' normalized matrix is retained as a separate, complete 91/91 audit asset. The CellForge baseline uses raw counts with fold-local TMM/log2-CPM so normalization is fitted inside each training fold; this is a research adaptation rather than exact reproduction of the authors' normalized-matrix model. The model is refit on the full discovery set and evaluated once on Cohort 3.

The report includes ROC-AUC with a stratified patient-bootstrap interval, average precision, accuracy, balanced accuracy, sensitivity, specificity, Brier score, confusion matrix, selected feature IDs, model-selection metadata, and source-file SHA-256 values.

### Prespecified biological-signature comparison

In addition to the all-transcript baseline, CellForge now evaluates the source-pinned LymphoMAP marker sets from the authors' repository (`utils/genesets.yaml`, commit `d77d13bd58171b93383536d457bae50777a0755e`): LN (21 versioned Ensembl IDs), FMAC (20) and TEX (20). The exact identifiers are preserved in `GSE325315_prespecified_signatures.json` with source commit and genome annotation metadata.

Each signature is a separate fixed-feature model. TMM/log2-CPM normalization is fitted on the training fold before the fixed feature selector; the signature is never re-selected using Cohort 3. Hyperparameter selection uses 5-fold × 5-repeat stratified CV on Cohorts 1+2 only, and the locked Cohort-3 holdout is evaluated once. The report stores separate metrics, bootstrap intervals, selected nonzero coefficients and the signature-file SHA-256 under `prespecified_signature_analysis`. The aggregate API exposes this comparison without patient-level rows.

These models are a prespecified biological comparison, not direct clinical validation. They are not pooled with the all-transcript model, and published AUC values are not substituted for CellForge's own results.

The first executed Cohort-3 holdout (35 participants; 25 R / 10 NR) produced ROC-AUC 0.616 (95% patient-bootstrap CI 0.404–0.808), average precision 0.814, balanced accuracy 0.52, sensitivity 0.84, specificity 0.20 and Brier score 0.276. This is weak, uncertain exploratory performance and is not eligible for model promotion. Cohort 3 must not be reused for further model selection.

The source-pinned fixed-signature comparison was also evaluated on the same locked holdout (35 participants; 25 R / 10 NR), using the same fold-local TMM/log2-CPM and training-only 5×5 CV. All classification metrics use the fixed 0.5 probability threshold.

| Model | ROC-AUC (95% patient-bootstrap CI) | Balanced accuracy | Sensitivity | Specificity |
|---|---:|---:|---:|---:|
| All-transcript baseline | 0.616 (0.404–0.808) | 0.52 | 0.84 | 0.20 |
| LN | 0.680 (0.448–0.880) | 0.66 | 0.72 | 0.60 |
| FMAC | 0.712 (0.504–0.896) | 0.57 | 0.44 | 0.70 |
| TEX | 0.632 (0.424–0.828) | 0.57 | 0.64 | 0.50 |

FMAC had the highest observed AUC in this run; LN had the highest balanced accuracy. The bootstrap intervals are wide and overlap substantially. These small-sample estimates do not establish statistically reliable superiority, calibration for clinical decisions, or transportability. The result is a model-development comparison only; no signature is promoted.

## Reproduce

    make fetch-gse325315
    make train-gse325315-cfrna

The CI workflow runs the downloader and baseline in sequence. It stores:
- GSE325315_counts_raw_cart_paper.csv.gz
- GSE325315_sample_mapping.csv (GEO library-to-GSM crosswalk)
- GSE325315_author_sample_mapping.csv (exact author suffix-to-library crosswalk)
- GSE325315_official_sample_metadata.tsv
- GSE325315_official_normalized_counts.tsv.gz (authors' normalized matrix; 91/91 sample coverage; audit asset)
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
2. Author-supplement PFS event/time fields are available and joined by public matrix sample ID. `pfs_time_km_days` is capped for plotting; the exact time-to-event definitions require scientific review, and CellForge has not yet fitted or validated a survival model.
3. The study's public R/NR labels are preserved; CellForge does not claim independent access to the source medical records or PET images.
4. The paper's own predictive-model results use a separate Monte Carlo cross-validation analysis. CellForge's holdout scores must be computed from its own pipeline and never reported as a replication of the publication.
5. The model remains research-only. No clinical use, treatment recommendation, patient selection, or autonomous therapy decision is authorized.
6. One model track does not validate the remaining CRS, ICANS, ICAHT, CAR design, or manufacturing workflow modules.

A successful CI run proves this pipeline is reproducible in the tested software environment. It does not alone establish product-level TRL 5. The target module still needs review of pre-specified acceptance criteria, independent scientific review, deployment in a relevant research environment and end-to-end application evidence.

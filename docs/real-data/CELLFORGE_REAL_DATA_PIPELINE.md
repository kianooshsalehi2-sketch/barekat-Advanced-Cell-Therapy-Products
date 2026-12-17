# CellForge real-data pipeline

**Review date:** 2026-12-15  
**Scope:** research-stage CAR-T response and toxicity analysis. This document does not authorize clinical use.

## 1. Separation of model tracks

The legacy application model in `src/barekat_cell_therapy/ml/trainer.py` expects synthetic CAR-type, HLA, and tumor-antigen-expression features. The currently staged real cohorts do not provide that same feature contract. They must not be forced into the legacy schema by zero-filling or renaming unrelated biological measurements.

CellForge therefore uses separate, versioned data/model tracks:

| Track | Input modality | Target | Current disposition |
|---|---|---|---|
| Response baseline | Pretreatment PBMC immune-cell frequencies, cell ratios, B-cell category and TNF/NF-kB signature | Response at 1 or 3 months | Research-only baseline script added for GSE267097 |
| cfRNA response | Pretreatment plasma cfRNA | One-year PET response / follow-up-defined response | GSE325315 counts, GEO metadata, exact 91-sample library-to-GSM mapping and pinned author-supplement PFS fields staged; survival modeling pending endpoint review |
| CRS | CAR-T product expression and patient CRS grade | CRS occurrence or grade | GSE200296 candidate; class imbalance is severe |
| ICANS | CSF/cellular measurements and neurological phenotype | ICANS mechanism/severity | GSE269379 is case-enriched and lacks a suitable CAR-T no-ICANS control cohort |
| ICAHT | Bone-marrow and clinical cytopenia measurements | Cytopenia occurrence, duration and grade | GSE216005 requires access and endpoint review |

No cohorts are concatenated into one training table. A model is tied to one modality, one endpoint definition, a specific preprocessing version and a traceable cohort manifest.

## 2. First real response baseline: GSE267097

The staged file is:

`data/real/GSE267097/250126_Features_for_model.csv`

The published study describes 57 patients with DLBCL treated with anti-CD19 CAR-T products (axi-cel or tisa-cel). The public feature export has 58 rows and 58 unique patient IDs. The source analysis notebook explicitly excludes six IDs (`Poc-6` through `Poc-11`) before its model analysis. Applying those same exclusions yields 52 patient rows: 38 `R` and 14 `NR`.

The staged feature table contains 25 model features after removal of the row index, patient identifier, outcome and `Bcategory_number`. `Bcategory` is mapped using the source notebook's coding: `not_defined=0`, `malignant=-1`, `healthy_like=1`. The response label map used by that notebook is `R=1`, `NR=0`.

### Reproducible baseline

Run:

```bash
python scripts/train_real_response_baseline.py
```

The script performs one leave-one-patient-out prediction per included patient using a fixed logistic-regression pipeline with median imputation and standard scaling. It reports ROC-AUC, average precision, accuracy, balanced accuracy, sensitivity, specificity, Brier score, confusion matrix and a patient-resampled AUC interval.

To save a separate research artifact:

```bash
python scripts/train_real_response_baseline.py --save-model --output-dir data/models/research
```

The resulting bundle is explicitly marked research-only and is not loaded by the current production API. No independent external-validation result is produced by this script.

### Why this is not yet a production model

- The feature export has 58 rows while the paper reports 57 patients. The six exclusions are reproduced from the source notebook, but the complete patient-to-GEO reconciliation remains open.
- The features are derived summaries, not raw single-cell counts or a complete clinical export.
- The endpoint is the published `response_1m_or_3m` field. The timepoint-specific clinical definition must remain attached to every result.
- Internal leave-one-out estimates are not independent external validation.
- The external Haradhvala-derived table is currently quarantined because its binary `R` label and patient mapping have not been reconciled to the source categories.

## 3. External validation candidate: GSE197268 / Haradhvala

The original GEO series describes 32 patients and 109 longitudinal samples. The derived file used in the published analysis repository contains only 20 baseline rows. It is not the full GEO cohort.

The original and subsequent source literature distinguish durable/long-term response, relapse and non-response. The 20-row export contains only `R` and `NR`; the derived mapping must be checked against the patient-level supplementary metadata before scoring it as an external validation set. The export's `Product` 0/1 coding must also be traced.

Until that mapping is verified:
- do not train on this file;
- do not report an external AUC using it;
- do not merge it with GSE267097;
- do not infer that the label `R` means responder solely from its column name.

## 4. Priority additional cohorts

### GSE325315 — primary cfRNA cohort, files staged

The March 18, 2026 Cell Reports Medicine publication describes 91 patients with LBCL treated with axi-cel across three cohorts (28, 28 and 35 patients). It uses pre-infusion plasma cfRNA and describes the third cohort as validation. The endpoint is one-year PET response, with the latest follow-up used for patients with less than one year of follow-up.

The GEO raw-count matrix, the authors' pinned normalized modeling matrix (`counts_norm_cart_paper.tsv.gz`), official sample metadata, GEO Series Matrix, extracted sample metadata and mapping file are acquired from versioned sources and staged in `data/real/GSE325315/`. The matrix contains 60,708 features and 91 library columns; the GEO Series Matrix contains 91 GSM records. The exact mapping extracts the library name from both `!Sample_title` (subject alias) and `!Sample_description` (Library name), requires the two strings to agree, requires unique library and GEO identifiers, and requires exact set equality with the matrix columns. The resulting `GSE325315_sample_mapping.csv` contains 91 one-to-one mappings with no unmatched aliases.

The preserved GEO annotations show Cohort 1/2/3 counts of 28/28/35 and response annotations of 64 R / 27 NR. Direct raw-string overlap between matrix library names and GSM accessions is zero because these are different identifier namespaces; the alias reconciliation is the relevant integrity check.

The public pseudonymous subject aliases, GEO accessions and author-supplement sample IDs now reconcile one-to-one across all 91 records. The supplement provides `pfs_event`, `pfs_time_fu_days`, `last_fu_days`, `days_to_death` and `in_12mo_cohort`; the capped `pfs_time_km_days` field is retained only as a source field. The response baseline uses the authors' normalized matrix and L1 logistic model with fold-contained expression filtering and 5×5 repeated stratified CV. The binary cfRNA baseline remains research-only, and no time-to-event model is fitted. Intake does not establish multi-site external predictive validity or connect the cohort to production inference.

### GSE153437 / GSE153438 — independent-center tumor-expression cohorts

Two related Moffitt Cancer Center GEO subseries are now registered as orthogonal external-validation candidates from the GSE153439 super-series:

- **GSE153437:** 25 pretreatment LBCL tumor-biopsy RNA-seq samples. The published study distinguishes severe neurotoxicity grade 3–4 from low grade and durable response (DR) from non-durable response (NDR), with some samples marked insufficient follow-up. The available submitter matrix is DESeq2-normalized expression, not raw counts.
- **GSE153438:** 36 pretreatment LBCL tumor-biopsy NanoString IO360 samples (770 genes), with severe-neurotoxicity and durable-response annotations.

These Moffitt cohorts are independent-center relative to Dana-Farber GSE325315 and may support pre-specified orthogonal tumor-microenvironment signature checks. They are not plasma cfRNA and cannot directly validate the GSE325315 classifier. They are two assay subseries of one super-series; patient overlap is not established, so they must not be pooled or counted as two independent cohorts until a patient-level crosswalk proves independence. Preserve insufficient-follow-up labels, do not infer missing outcomes from sample titles, and do not automatically relabel the source neurotoxicity grade as ASTCT ICANS. Their small sample sizes do not support stand-alone toxicity prediction.

### Haematologica 2026 — independent-center plasma-miRNA candidate (metadata audited; model blocked)

The prospective Bologna study reports 53 patients treated with anti-CD19 CAR-T, 573 detectable pre-lymphodepletion plasma miRNAs, and separate endpoints for grade >=2 CRS, any/grade >=2 ICANS, and 3-/12-month response. It is a different analyte and assay from GSE325315 mRNA cfRNA, so it is not a direct validation cohort for that classifier. The publication reports exploratory LOOCV/feature-selection results, not external validation.

A reproducible metadata-only intake is available:

```bash
make fetch-haematologica-2026-mirna-metadata
```

The script downloads the public NCBI BioSample XML for BioProject `PRJNA1062594`, extracts only pseudonymous sample/patient identifiers, specimen and disease, and writes `biosample_manifest.tsv` plus a SHA-256-bound `biosample_audit.json`. It deliberately excludes age, sex, exact dates, contact details and addresses.

**Blocking data-quality finding:** the public SRA/BioSample range contains 61 unique sample names, 61 unique SRA sample accessions and 61 unique pseudonymous patient codes (002–062), while the article's clinical analysis contains 53 patients. The eight-code discrepancy is unresolved. The supplements provide differential-miRNA summaries, not a patient-level 573-miRNA expression matrix. Do not infer that the eight are technical replicates or controls; do not build a matrix or train until the patient inclusion crosswalk, outcome labels, product covariates and raw-read provenance are reconciled.

Sources: [peer-reviewed article](https://haematologica.org/article/view/14143), [NCBI BioProject PRJNA1062594](https://www.ncbi.nlm.nih.gov/bioproject/PRJNA1062594).

### GSE290722 — independent PBMC response-research candidate

GSE290722 is a 2025 longitudinal PBMC single-cell RNA/TCR study of 32 enrolled axi-cel LBCL patients; 29 consented to outcome analysis. The primary paper reports LtR=13, R=8 (relapsed), NR=8. GEO lists 184 sample records across leukapheresis/baseline and post-infusion weeks 4, months 6 and 12. The author-supplied `GSE290722_metadata.csv.gz` contains per-cell response and timepoint labels but no patient identifier. CellForge obtains the patient alias from the GSM sample filename and joins it to the author metadata only through exact cell-ID matches between `Cell.id` and the baseline Leukapheresis RNA sample header. The intake retains all 32 baseline processed RNA matrices unchanged and uses their first CSV header row only for the crosswalk. Cells without an unambiguous exact match, and all post-infusion cells, are excluded from the baseline patient manifest. The source paper identifies P13 as insufficient single-cell yield and reports removal of 10,677 doublet-enriched cells.

Run:

```bash
python scripts/download_geo290722.py --output-dir data/real/GSE290722
```

The intake downloads the public GEO Series Matrix and per-cell author metadata, then downloads and retains 32 baseline Leukapheresis RNA CSV.gz matrices under `data/real/GSE290722/baseline_rna/`. Their combined size is 342,594,688 bytes. Each retained file has a source URL, GSM accession, participant alias, byte count and SHA-256 in `GSE290722_intake_report.json`. The crosswalk reads only the first CSV header row to obtain cell barcodes and does not load expression values into the model. The exact mapping covers 156,548 baseline cell IDs and 32/32 GSM aliases; the per-cell metadata mapping coverage is 100%, with no unmatched baseline rows or conflicting response labels. The 29 published outcome counts match (LtR=13, R=8 relapsed, NR=8); 3 mapped aliases are Unknown. Raw FASTQ files are not retrieved because access is controlled under a Kite Pharma Data Use Agreement.

**Critical label semantics:** `LtR` means long-term responder; `R` means relapsed; `NR` means non-responder. `R` is not responder. The 29 outcome-consenting patients are the clinical units of analysis; cells and 184 sample records are not additional independent patients. Only baseline/leukapheresis data may be considered for a pre-infusion feature-transfer analysis. Post-infusion measurements must not leak into baseline prediction.

This PBMC single-cell RNA cohort is an independent feature-transfer research candidate relative to GSE267097. Patient-level cross-study overlap and feature/cell-type harmonisation remain pending. The GEO Series Matrix also lists TCR samples, but TCR matrices are not part of this retained baseline RNA intake. It is not plasma cfRNA and cannot directly validate GSE325315. No model training or external validation is claimed by this intake workflow; clinical_use=false.

### GSE273170 — independent PBMC response-research candidate

GSE273170 is registered as a separate 50-patient axi-cel LBCL study with 81 GEO sample records spanning PBMC/infusion-product RNA, TCR and ADT modalities at baseline/apheresis and post-infusion day 7/day 14. The paper also reports a separate 99-patient ZUMA-1 validation analysis; those published summaries are not CellForge patient-level evaluation data.

Run the public metadata and archive audit:

```bash
python scripts/download_geo273170.py --output-dir data/real/GSE273170
```

The CI intake downloads the small public GEO Series Matrix, checks accession/title annotations, exports a minimized manifest containing public pseudonymous CAR aliases and sample modality/timepoint, and records byte sizes and SHA-256 hashes. Because 81 GSM records currently expose only 10 unique aliases versus 50 published patients, the patient-level mapping gate is blocked. The large supplementary tar is deliberately not downloaded or audited by CI until that discrepancy is resolved; its archive status is recorded as `NOT_DOWNLOADED`. Raw scRNA/scTCR data associated with dbGaP `phs002922.v2` are controlled-access and are not retrieved.

This is a candidate for an independently reviewed PBMC feature/signature transfer assessment relative to GSE267097. It is **not** plasma cfRNA, cannot validate the GSE325315 cfRNA classifier, and must not be pooled with cfRNA, tumor-tissue or toxicity cohorts. Clinical response endpoint mapping and patient-level cross-study overlap remain pending; model training and external scoring are disabled until those gates pass.

### GSE200296 — CRS exploratory cohort

The GEO series contains 43 CD22 CAR-T product NanoString samples. The source publication describes 40 CRS cases and only 3 samples without CRS. The GEO FTP inventory exposes a 409,600-byte `GSE200296_RAW.tar` containing the 43 per-sample RCC gzip files and a 90 KB Series Matrix file. Both reviewed public source assets are now staged in `data/real/GSE200296/`.

The intake and descriptive QC have been executed in CI. The output contains 43 RCC samples and an unnormalized raw-count matrix with 794 probe features, source/extract hashes and a descriptive QC report. The pipeline validates gzip CRC, safe archive member paths, Code_Summary parsing, probe-panel consistency and exact RCC-to-GEO sample matching. It preserves raw integer counts and does not normalize or infer clinical labels.

The published 40:3 CRS/no-CRS class balance is too imbalanced for a reliable stand-alone clinical occurrence predictor. Use this cohort for exploratory product-expression and label-audit work only; independent patient-level endpoint reconciliation is still required. Re-run the acquisition and QC with:

```bash
make fetch-gse200296
make qc-gse200296
```

### GSE269379 — ICANS mechanism cohort

The three small public sample-metadata and pool-mapping files are now staged in `data/real/GSE269379/`; the large single-cell/TCR archive is not downloaded. The sample-metadata extract contains 8,661 rows and eight source columns. The unnamed leading source index is reported as `source_row_id`, while the raw source values remain unchanged. The two pool mappings are parsed as explicit tab-delimited, two-column files: 3,720 rows for pool 1 and 254 rows for pool 2. Source gzip bytes and extracted-file hashes are recorded in `metadata_intake_report.json`.

Re-run the metadata acquisition if needed:

```bash
make fetch-gse269379-metadata
```

The downloader does not infer a clinical ICANS label or a patient-level case/control mapping. This is a small CSF/cellular cohort enriched for ICANS cases; neurological comparator samples are not equivalent to CAR-T-treated patients who did not develop ICANS. It remains mechanistic metadata only and is not suitable for ICANS occurrence prediction.

### GSE216005 — ICAHT mechanism cohort

The small public GEO Series Matrix and sample-level annotations are staged in `data/real/GSE216005/`. The extracted Series Matrix contains 22 sample records, with repeated characteristics preserved as separate fields and SHA-256 provenance recorded in `metadata_intake_report.json`. The approximately 807 MB supplementary archive and privacy-restricted EGA raw data are not downloaded.

Re-run the metadata acquisition if needed:

```bash
make fetch-gse216005-metadata
```

Clinical cytopenia grade, onset timing, attribution and patient mapping remain unresolved and must not be inferred from sample annotations. The cohort is mechanistic research only until patient-level endpoint review and appropriate comparator design are complete.

### GSE307356 — mechanistic support only

The GEO series contains in-vitro human monocyte perturbation data, not a patient-level CAR-T outcome cohort. Associated clinical plasma/proteomic material must be evaluated separately for patient-level labels and access rights.

## 5. Data-engineering controls

Every future intake must include:
1. Source accession, publication and exact file URL.
2. Acquisition date, byte size and SHA-256.
3. GEO sample-to-patient mapping, with repeat samples identified.
4. Tissue, assay, collection timepoint and treatment product.
5. Endpoint definition, label mapping, censoring and missingness.
6. Inclusion/exclusion criteria and reason for every excluded patient.
7. Feature units, transformations and software versions.
8. Data-use and access restrictions.

All train/test and cross-validation partitions are patient-grouped. Feature selection, imputation, scaling and model fitting occur inside each training fold. External-validation patients must not participate in feature selection, hyperparameter tuning or calibration.

## 6. Current development boundary

The synthetic generator remains available only as a demo/test fixture for the legacy CAR/HLA simulation path. The new GSE267097 baseline is a separate research path. It must not be exposed as clinical decision support or wired into the live prediction endpoint until its input schema, independent validation, safety controls and target-environment integration are accepted.

## 7. Research cohort catalog API

A read-only catalog route exposes public cohort provenance and readiness gates to the research dashboard:

- `GET /api/v1/ml/research/cohorts`
- `GET /api/v1/ml/research/cohorts/{accession}`

The routes are protected by the viewer role when authentication is required. They return only curated study metadata, source URLs, data-availability status, permitted-use notes and quality gates. They do not return patient-level records, file-system paths, trained models or predictions. The responses explicitly identify the scope as research-only and clinical use as false. This endpoint integrates catalog visibility into the application; it does not claim that a cohort is model-ready or that the prediction API uses the cohort.

## 8. Toxicity metadata integrity validation

After acquiring the public metadata-only ICANS and ICAHT files, run:

```bash
make validate-toxicity-metadata
```

The validator re-hashes every retained compressed source and extracted CSV, verifies report paths against the candidate registry, and requires explicit `patient_level_endpoint_mapping=NOT_PERFORMED`, `clinical_event_label_mapping=NOT_PERFORMED`, `model_training=NOT_PERFORMED` and `clinical_use=false` flags. It also checks that the GSE216005 Series Matrix still contains 22 sample records. This is a provenance and scope validator; it does not establish a clinical endpoint or predictive validity.


## 9. Latest CI and ingestion evidence

The GitHub Actions run completed successfully on 2026-12-15: [run 49524234504](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49524234504). It passed 67 unit tests, Ruff lint, the immutable real-data snapshot validator, the GSE267097 research baseline, GSE325315 and GSE200296 acquisition/QC, GSE269379/GSE216005 metadata-only intake and validation, synthetic simulation acceptance, full Compose integration and the API Docker image build. The data-ingestion job committed its verified outputs and manifests to the feature branch.

These results demonstrate reproducible software/data engineering and synthetic simulation behavior. They do not establish independent biological predictive performance, patient-level endpoint validity or clinical utility. Product-level TRL remains 3 pending the acceptance gates in [docs/TRL.md](../TRL.md).

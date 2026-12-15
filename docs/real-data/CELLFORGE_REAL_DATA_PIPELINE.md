# CellForge real-data pipeline

**Review date:** 2026-12-15  
**Scope:** research-stage CAR-T response and toxicity analysis. This document does not authorize clinical use.

## 1. Separation of model tracks

The legacy application model in `src/barekat_cell_therapy/ml/trainer.py` expects synthetic CAR-type, HLA, and tumor-antigen-expression features. The currently staged real cohorts do not provide that same feature contract. They must not be forced into the legacy schema by zero-filling or renaming unrelated biological measurements.

CellForge therefore uses separate, versioned data/model tracks:

| Track | Input modality | Target | Current disposition |
|---|---|---|---|
| Response baseline | Pretreatment PBMC immune-cell frequencies, cell ratios, B-cell category and TNF/NF-kB signature | Response at 1 or 3 months | Research-only baseline script added for GSE267097 |
| cfRNA response | Pretreatment plasma cfRNA | One-year PET response / follow-up-defined response | GSE325315 prioritized; files not yet staged |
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

### GSE325315 — primary next acquisition target

The November 18, 2026 Cell Reports Medicine publication describes 91 patients with LBCL treated with axi-cel across three cohorts (28, 28 and 35 patients). It uses pre-infusion plasma cfRNA and describes the third cohort as validation. The endpoint is one-year PET response, with the latest follow-up used for patients with less than one year of follow-up.

This is the highest-priority next acquisition because the publication reports a held-out cohort. The exact GEO sample inventory, processed count matrix, patient-level labels, follow-up/censoring and cohort IDs still need to be retrieved and reconciled. The 91-patient count in the paper must not be assumed to equal the number of GEO sample records.

### GSE200296 — CRS exploratory cohort

The GEO series contains 43 CD22 CAR-T product NanoString samples. The source publication describes 40 CRS cases and only 3 samples without CRS. The GEO FTP inventory exposes a 409,600-byte `GSE200296_RAW.tar` containing the 43 per-sample RCC gzip files and a 90 KB Series Matrix file.

Acquire and validate the source files with:

```bash
make fetch-gse200296
```

The intake script `scripts/download_geo200296.py` downloads only the two reviewed GEO assets, extracts only flat `GSM*.RCC.gz` members (without `tar.extractall`), validates every gzip CRC, rejects unsafe archive paths, computes SHA-256 hashes, exports unmodified GEO sample annotations, and requires an exact match between the 43 RCC accessions and Series Matrix sample IDs. It then parses each NanoString Code_Summary block into an unnormalized raw-count matrix:

- `GSE200296_counts_matrix.csv.gz`: one row per probe, retaining CodeClass, Name and Accession, with one column per GEO GSM sample; raw integer counts only.
- `GSE200296_sample_metadata.csv`: original GEO sample-level annotations, with repeated characteristics preserved as separate columns.
- `GSE200296_rcc_attributes.csv`: instrument/sample attributes, keeping the RCC sample identifier distinct from the GEO accession.
- `download_metadata.json`: per-file SHA-256, byte sizes, sample reconciliation, probe-panel consistency and explicit "not performed" flags for normalization, label mapping and model training.

The raw-count adapter requires the same probe key set across all samples. It preserves control probes, including controls with an empty accession, and fails closed on duplicate features, missing/non-integer/negative counts or mismatched probe panels. Counts are not normalized and no feature selection, training or outcome inference is performed by intake.

Run a descriptive assay QC summary after a successful intake:

```bash
make qc-gse200296
```

The QC report computes unnormalized sample totals and code-class feature/count summaries, joins available instrument attributes, and records the count-matrix hash. It does not define acceptance thresholds, normalize counts, compare CRS groups, use CRS labels or train a model. Assay acceptance must be judged against the panel-specific NanoString documentation and the study's experimental protocol.

The intake deliberately preserves CRS-related sample annotations as raw strings. It does not infer a binary label, map CRS grades, train a model, or merge the cohort with GSE267097. The published 40:3 class balance is too imbalanced for a reliable stand-alone clinical occurrence predictor. Use this cohort for exploratory product-expression and label-audit work only; independent patient-level endpoint reconciliation is still required.

### GSE269379 — ICANS mechanism cohort

Acquire the three small public sample metadata and pool mapping files without retrieving the large single-cell/TCR archive:

```bash
make fetch-gse269379-metadata
```

The downloader preserves the original compressed GEO files, exports lossless CSV extracts, checks row widths and byte/hash provenance, and updates the candidate registry. It does not infer a clinical ICANS label or a patient-level case/control mapping. The outputs remain mechanistic metadata only; they do not supply a valid CAR-T-treated no-ICANS comparator cohort.


This is a small CSF/cellular cohort enriched for ICANS cases. Neurological comparator samples are not equivalent to CAR-T-treated patients who did not develop ICANS. It may support mechanism exploration but not a predictor of ICANS occurrence.

### GSE216005 — ICAHT mechanism cohort

Acquire only the small public GEO Series Matrix and its sample-level annotations:

```bash
make fetch-gse216005-metadata
```

The downloader does not fetch the approximately 807 MB supplementary archive or privacy-restricted EGA raw data. It preserves the Series Matrix gzip source, exports sample annotations with repeated characteristics retained as separate columns, and records sample IDs and SHA-256 provenance. Clinical cytopenia grade, onset timing, attribution and patient mapping remain unresolved and must not be inferred from sample annotations.


The GEO series describes 22 bone-marrow sample records in a study of prolonged cytopenia following CD19 CAR-T. The article defines prolonged cytopenia as grade 3 or higher lasting beyond 30 days and reports an association with clonally expanded CX3CR1-high cytotoxic CD8 T cells expressing IFN-γ. GEO reports that privacy-restricted raw data are available through EGA; the FTP supplement also lists 22 per-sample tarballs, approximately 807 MB in total. The small Series Matrix file is not a substitute for patient-level phenotype data. Before intake or model use, verify data-access terms and map each sample to patient identity, cytopenia timing, grade, treatment product and attribution. This cohort supports mechanistic investigation until those fields are reconciled; it is not currently a validated ICAHT prediction set.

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

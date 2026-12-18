# CellForge real-data intake

This directory stores public research snapshots, source metadata, cohort-specific manifests, quality-control reports and candidate-study records. Every cohort has its own modality, endpoint and permitted-use boundary. These datasets are **not** one interchangeable training table.

## Dataset inventory

| Dataset | Data staged | Cohort / sample scope | Current role | Permitted use |
|---|---|---:|---|---|
| GSE267097 | Derived patient-level feature export and reproducible OOF artifacts | 58 source rows; 52 after six source-notebook exclusions; 25 model features | Internal response baseline | Research-only LOPO evaluation |
| GSE325315 | Raw GEO cfRNA counts, author-normalized matrix, GEO and author metadata, reconciled sample manifests, research-only model/report | 91 participants; Cohorts 1/2/3 = 28/28/35 | Primary plasma-cfRNA response research cohort | Locked same-institution Cohort-3 holdout only |
| GSE290722 | 32 processed baseline PBMC single-cell RNA matrices, author per-cell metadata, patient manifest and checksummed sample crosswalk in CI artifact | 32 enrolled; 29 consented outcomes; 184 GEO sample records; 156,548 baseline cell IDs | Independent baseline PBMC response-signature research candidate | Baseline only; cross-study harmonisation pending; raw FASTQ controlled-access |
| GSE248835 | Normalized tumor NanoString matrix and sample metadata/QC | 256 biospecimen records; 817 expression features | Orthogonal tumor-tissue reference | Separate exploratory analyses; not direct cfRNA validation |
| GSE153437 | Tumor RNA-seq normalized expression and sample metadata | 25 samples | Moffitt orthogonal signature candidate | Pre-specified exploratory signature checks |
| GSE153438 | Tumor NanoString normalized expression and sample metadata | 36 samples | Paired Moffitt assay subseries | Pre-specified exploratory signature checks |
| GSE200296 | Raw NanoString RCC/count matrix, sample metadata and descriptive QC | 43 samples; 794 probes; 40 CRS / 3 no-CRS | CRS exploratory assay cohort | Descriptive QC and exploratory feature review; no standalone predictor |
| JCI207142-WRS | Original supporting XLSX and curated 41-row WRS/IL-6/CRS/ICANS values in CI artifact | 41 ordered anonymous records | Highest-overlap post-infusion toxicity-monitoring cohort | Research-only; no patient-ID crosswalk, units not explicit, no pretreatment HLA/antigen data |
| GSE269379 | Public sample metadata only | Metadata-only; case-enriched | ICANS mechanistic candidate | Mechanistic research; no event prediction |
| GSE216005 | Public series/sample metadata only | 22 GEO sample records; restricted raw data | ICAHT mechanistic candidate | Mechanistic research after access and endpoint review |
| Haematologica 2026 miRNA | Privacy-minimized NCBI BioSample manifest and audit | 61 SRA/BioSample codes vs 53 published clinical patients | Independent-center plasma-miRNA candidate | Metadata audit only; model construction blocked |
| Haradhvala / GSE197268 derivative | Derived feature table | 20 baseline rows vs 32 GEO donors / 109 sample records | External response-validation candidate | Quarantined pending patient-label and product mapping |

## GSE267097 — internal response baseline

The paper describes 57 patients. The derived public feature CSV contains 58 rows and 58 unique patient IDs. The source analysis notebook excludes six IDs (Poc-6 through Poc-11); reproducing those exclusions leaves 52 rows, with 38 responders (R) and 14 non-responders (NR).

The separate leave-one-patient-out baseline reports ROC-AUC 0.8083 (patient-bootstrap 95% CI 0.6635–0.9334), balanced accuracy 0.7387, sensitivity 0.7632 and specificity 0.7143. This is internal evaluation on a derived feature export, not independent external validation and not a clinical model. The full CSV-to-GEO patient reconciliation remains open.

Run:

```bash
python scripts/train_real_response_baseline.py
```

A separate research-only model artifact can be generated with `--save-model`; it is not loaded by production inference and must not be represented as an approved model.

## GSE325315 — primary plasma cfRNA response cohort

The staged cohort contains 91 participants, with one-to-one reconciliation among public pseudonymous subject aliases, raw matrix libraries, GEO GSM accessions and the author-supplement sample IDs. Cohorts 1 and 2 (56 participants) are used for discovery and model selection; Cohort 3 (35 participants) is held out.

The CellForge raw-count baseline uses fold-local TMM/log2-CPM normalization, expression filtering, feature selection and L1 logistic regression. On the locked Cohort-3 holdout, ROC-AUC is 0.616 (patient-bootstrap 95% CI 0.404–0.808), balanced accuracy 0.52, sensitivity 0.84 and specificity 0.20. The result is weak and non-promotable. Cohort 3 is a same-institution holdout, not multi-site external validation. The CellForge analysis is a research adaptation, not an exact reproduction of the authors' normalized-matrix model.

PFS event/time fields are retained as source metadata but no survival model is fitted. The separate `response_pd_new` field is not substituted for the primary response label.

## GSE290722 — baseline PBMC single-cell response cohort

The completed public GEO intake retains all 32 processed baseline Leukapheresis RNA matrices under `data/real/GSE290722/baseline_rna/` in the 90-day CI artifact (342,594,688 bytes total; each source file has its own byte count and SHA-256). The Series Matrix contains 184 GSM records across RNA/TCR and baseline/post-infusion timepoints; this intake retains the 32 baseline RNA matrices, not TCR expression matrices.

The exact baseline cell crosswalk maps 32/32 GSM patient aliases and 156,548 baseline Cell.id values. The author per-cell metadata contains 405,775 rows; 156,548 baseline rows map with 100% coverage, with zero unmatched baseline rows, zero ambiguous Cell.id mappings and zero conflicting response labels. The patient manifest records 13 long-term responders (LtR), 8 relapsed (R), 8 non-responders (NR) and 3 Unknown. The 29 published outcome counts (13/8/8) match. **R means Relapsed, not Responder.**

The crosswalk reads only the first CSV header row from each retained baseline matrix to match cell barcodes; expression values are preserved in the original compressed source files but are not used in this intake to fit or validate a model. Raw FASTQ remains controlled-access under the study's data-use agreement and is not downloaded. This is a PBMC single-cell research track, not plasma cfRNA and not direct validation of GSE325315. Cross-study patient overlap and feature/cell-type harmonisation are still pending; clinical_use=false.

Re-run the intake with:

```bash
python scripts/download_geo290722.py --output-dir data/real/GSE290722
```

## Blocked and orthogonal cohorts

### Haradhvala / GSE197268

The GEO series describes 32 donors and 109 longitudinal samples; the staged derived table contains 20 baseline rows. The source literature distinguishes durable response, relapse and non-response. The binary R/NR labels and Product 0/1 coding have not been reconciled to patient-level source metadata.

Do not train on this file or report external-validation metrics until patient IDs, response categories, product coding and feature units are mapped.

### GSE248835 and Moffitt GSE153437/GSE153438

These are tumor-tissue expression datasets, not plasma cfRNA. GSE248835 contains 256 sample records and an author-normalized NanoString matrix. It is not an independent validation cohort for signatures derived from the same ZUMA-7 study.

The two Moffitt subseries contain 25 RNA-seq and 36 NanoString samples. Fifteen shared specimen tokens indicate paired assay subseries within one super-series, not two independent cohorts. Response labels match in 15/15 pairs; neurotoxicity labels differ for one specimen (EXP964RNA13). Exclude that discordant pair from paired neurotoxicity analysis pending source adjudication. Do not relabel source neurotoxicity grades as ASTCT ICANS without a documented crosswalk.


### JCI207142-WRS — post-infusion CAR-T toxicity monitoring

The official JCI207142 supporting-values workbook is downloaded in CI with pinned source byte count (1,194,594) and SHA-256, then parsed into a 41-row curated CSV. The extraction uses the patient plasma panels Figure 1H, 1K, 2B, 3A and 3C. It checks row-by-row that post-infusion WRS agrees with the CRS, ICANS and WRS/IL-6 panels, and that post-infusion IL-6 agrees with the WRS/IL-6 panel. The original XLSX, curated CSV and validation report are retained as a CI artifact.

The workbook does not supply publisher-issued patient IDs or a row-level identity crosswalk. CellForge technical row keys are based only on source row order and must not be used to link to other studies. The numerical workbook cells do not explicitly state WRS/IL-6 units; values remain unchanged without unit conversion. This cohort is an early post-infusion toxicity-monitoring source, not a pretreatment response cohort. It does not contain HLA or tumor-antigen expression. Use it as a separate research-only module, with clinical_use=false.

### Synthetic design-data staging

CI deterministically generates a 300-row synthetic CAR-T engineering cohort using the existing generator and seed 42. It supplies synthetic HLA, tumor-antigen, CAR-type and heuristic response/design fields that are absent from the selected real cohorts. The binary synthetic Neurological_Toxicity field is not an ICANS grade. The cohort stays in a separate artifact and is never pooled with real patient rows for model evaluation. See data/synthetic/README.md and data/combined/README.md.

### GSE200296 — CRS

The 43-sample NanoString cohort has 40 CRS and only 3 no-CRS samples. The current report is descriptive assay QC only: normalization, feature selection, outcome comparison and model training were not performed. The class imbalance and endpoint mapping limitations prohibit a standalone occurrence predictor.

### GSE269379 and GSE216005 — ICANS / ICAHT

These are metadata/mechanistic candidates, not validated prediction cohorts. GSE269379 lacks an adequate CAR-T-treated no-ICANS comparator. GSE216005 requires access review and patient-level cytopenia grade/timepoint reconciliation; privacy-restricted raw data are not staged.

### Haematologica 2026 plasma miRNA

The public BioSample/SRA metadata audit finds 61 unique pseudonymous sample codes, while the publication reports 53 clinical patients. The eight-code discrepancy is unresolved. The supplements do not provide a patient-level 573-miRNA expression matrix, and raw reads have not been processed. Do not infer which eight records were excluded or build a model until the patient inclusion crosswalk and endpoint labels are reconciled. This small-RNA assay must remain separate from mRNA cfRNA.

## Provenance and validation rules

1. Preserve immutable source snapshots, acquisition details, byte counts and SHA-256 hashes.
2. Keep source accessions, sample IDs, patient IDs and endpoint definitions distinct; document every mapping.
3. Do not merge different assays, modalities, timepoints or endpoint definitions without a pre-specified harmonization protocol.
4. Use patient identity as the grouping unit for all training and evaluation splits.
5. Fit imputation, normalization, scaling, feature selection and model parameters inside the training folds.
6. Keep CRS, ICANS and ICAHT endpoints separate.
7. Do not use synthetic data as evidence of biological validity.
8. Keep research-only outputs out of clinical recommendations and production inference.

## Manifest layout

- `manifest.json` is the legacy immutable-file manifest for the GSE267097 and Haradhvala derived feature exports. It does **not** enumerate every newly staged cohort file.
- `candidate_studies.json` is the reviewed cohort registry and permitted-use catalog.
- Each acquired cohort has its own intake, reconciliation, QC or artifact report with cohort-specific source hashes and limitations.
- The CI real-data workflow reruns the configured cohort acquisition, integrity checks and research baselines and retains generated reports/models as workflow artifacts.

A registry entry or successful download is not approval for model training. Each cohort must pass its own source, identity, endpoint, assay and access gates. See `docs/real-data/CELLFORGE_REAL_DATA_PIPELINE.md`, `docs/trl/TRL4_ACCEPTANCE_MATRIX.md` and the cohort-specific reports for further detail.

## Four-stage dataset lifecycle register

The authoritative lifecycle fields are stored in `candidate_studies.json` for every candidate source:

1. **Identification** — the source record/link is known and its verification level is explicit.
2. **Download** — exact tracked files, metadata-only snapshots, CI-artifact-only material, public downloads not yet acquired, controlled-access requests and unavailable aggregate-only sources are distinguished.
3. **Processing** — intake, parsing, matrix/QC, research analysis, quarantine or not-started status is recorded.
4. **Quality** — file integrity is separated from patient identity, endpoint, timepoint, product, assay compatibility and independent-validation readiness.

Only files verified in the reviewed Git tree are counted as repository downloads. CI artifacts and portal content are not treated as persisted repository files. Every candidate has `clinical_use_allowed=false`.

Detailed, human-readable status matrix: [DATASET_LIFECYCLE_INVENTORY_2026-12-18.md](../../docs/research/DATASET_LIFECYCLE_INVENTORY_2026-12-18.md).

Automated integrity checks: `tests/test_dataset_lifecycle_inventory.py`.


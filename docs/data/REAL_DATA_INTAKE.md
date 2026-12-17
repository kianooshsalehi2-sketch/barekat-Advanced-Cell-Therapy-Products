# Real CAR-T cohort data intake

**Status:** Intake pipeline implemented; downloaded data and runtime SHA-256 values are produced by the GitHub Actions workflow artifact.

## Why these two cohorts are handled separately

- **GSE325315** is pretreatment plasma cfRNA from 91 axi-cel-treated LBCL patients, split into three cohorts (28, 28, 35). The public GEO supplement is an author-provided count matrix (GSE325315_counts_raw_cart_paper.csv.gz, listed at approximately 2.7 MB). The GEO Series SOFT record explicitly says raw sequencing reads are not shared because of patient privacy concerns. Therefore, the public count matrix must not be described as FASTQ/raw sequencing data.
- **GSE267097** is single-cell RNA-seq of pretreatment peripheral blood and CAR-T products from a 57-patient DLBCL cohort. GEO provides annotated cell metadata (approximately 4.3 MB), a file inventory, a 2.3 GB 10x matrix archive, and a 1.6 GB annotated Seurat RDS object. The initial workflow retrieves the metadata and inventory. The two large objects are optional manual-workflow inputs.

These assay types are biologically different. Do not concatenate cfRNA and single-cell expression values into one model matrix. GSE267097 should initially be used as a separate immune-cell context/orthogonal research cohort unless a pre-specified cross-platform validation design is justified.

## What has been added

- scripts/real_data_intake/intake.py: downloads source files, verifies gzip integrity, computes SHA-256, parses GEO SOFT sample records and the GSE267097 file inventory, removes only fully identical duplicate table rows, and creates processed table copies and a JSON/Markdown quality report.
- .github/workflows/real-data-intake.yml: runs automatically when the intake code/manifest is added or changed, and can be manually dispatched. It stores raw/interim/processed data and reports as a 14-day GitHub Actions artifact rather than committing patient-level data to the public repository.
- data/real/cohort_intake_manifest.json: source URLs, cohort roles, expected source listing sizes, assay types, known limitations, and reuse cautions.

## Run

Automatic run: push a change to this workflow, the intake script, or the cohort manifest on main.

Manual run: GitHub → Actions → Real CAR-T cohort data intake → Run workflow.

Enable include_gse267097_raw_tar only when the 2.3 GB 10x archive is required. Enable include_gse267097_seurat_rds only when the RDS object is required. The default run is intentionally limited to smaller metadata and count-matrix files.

## Output layout

The workflow artifact contains:

- data/raw/GSE325315/: source count matrix and GEO metadata files.
- data/raw/GSE267097/: annotated cell metadata and GEO file inventory.
- data/interim/: extracted GEO records, sample manifest, and inventory.
- data/processed/: whitespace-normalized tables with blank and exact duplicate rows removed.
- quality_report.json and QUALITY_REPORT.md: download records, SHA-256, byte sizes, row/column counts, missingness, duplicate counts, numeric checks, and mapping gates.

## Data quality and clinical mapping rules

1. A GEO GSM record is not automatically one unique patient.
2. Candidate column names (for example response, patient_id, or donor_id) are not enough to prove a correct endpoint crosswalk.
3. No labels are inferred from group-level percentages, plots, or publication summaries.
4. No missing outcomes are imputed. No expression values are imputed in this stage.
5. Exact duplicate rows are removed only if every cell is identical. Conflicting repeated identifiers are reported for manual reconciliation.
6. A cohort is not model-ready until sample-to-patient linkage, endpoint definition, assay/timepoint, missingness, and duplicate handling have been reviewed and the analysis manifest is frozen.

## Licensing and privacy

The GEO Series records reviewed for these accessions do not expose a distinct dataset redistribution license field. Do not label the study data as MIT, CC-BY, or public domain unless the original source explicitly grants that permission. Keep the publication citation and accession with every derived result and check the article/source terms and institutional data-governance requirements before redistributing derived patient-level data.

Patient-level expression matrices and cell-level metadata are not committed to this public repository by default. They are placed in a short-retention workflow artifact so the intake can be audited without making a permanent public copy of the data.

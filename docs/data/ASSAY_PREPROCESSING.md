# CellForge assay-specific preprocessing and patient-level splits

This workflow creates analysis-ready tables from the public GSE325315 and
GSE267097 cohorts. It is a reproducible data-preparation step, not a clinical
prediction claim and not evidence of clinical validation.

## Assay separation

The two cohorts are processed independently. Their expression matrices are
never concatenated or treated as a shared feature space.

### GSE325315 — pretreatment plasma cfRNA

- Input: the author-provided count matrix distributed by GEO. This is not raw
  FASTQ; raw sequencing reads are not publicly supplied for this cohort.
- The 60,708 feature rows and 91 patient/sample columns are checked against the
  reconciled GEO subject/sample/outcome crosswalk before normalization.
- Each sample is normalized independently as counts per million (CPM), then
  transformed with natural `log1p`. No normalization parameter is learned from
  the validation cohort.
- Cohorts 1 and 2 form the discovery set and are divided into 70% training and
  30% internal validation, stratified by the published R/NR outcome.
- Cohort 3 remains fully held out as the study-reported validation cohort. It is
  not randomly mixed into training or internal validation.

### GSE267097 — pretreatment peripheral-blood PBMC scRNA-seq

- Input: the GEO 10x Matrix Market archive, the annotated GEO cell metadata and
  the reconciled patient-outcome crosswalk.
- Each 10x matrix accession is checked against its GEO SOFT sample record.
  It must be documented as peripheral-blood PBMCs **and** its GEO sample title
  must explicitly identify a pre-treatment/baseline or apheresis timepoint.
  Infusion-product, post-infusion, day-7/day-14, and ambiguous-timepoint titles
  are rejected even when the cells belong to a patient in the response crosswalk.
  This prevents post-treatment information from entering a pretreatment
  prediction baseline.
- Cell barcodes are reconciled as the canonical `Library + BARCODE`
  composite key. GEO's `patient_barcode` is retained as a distinct source alias;
  its barcode suffix is checked against `BARCODE`, and aliases are checked for
  uniqueness. This is necessary because some published library prefixes differ
  across the source fields (for example, `Library_0` versus `Sample_0`).
  Cell-level response labels are checked against the patient-level crosswalk
  using `response_1m_or_3m`.
The GSE267097 GEO series contains 16 GEX matrix libraries, but only libraries whose
GEO SOFT sample titles explicitly identify pre-treatment/baseline PBMCs enter
the pretreatment response matrix. Ambiguous titles such as pooled Anna_CART
libraries are not automatically accepted: their raw 10x cells and their
annotated metadata rows are excluded and counted in the QC report. Patients
without any cells in the verified baseline libraries are excluded from the
model-ready matrix and patient split manifest; the report records this count.
This avoids assuming that an ambiguous library is pretreatment based only on
patient identity or outcome availability.
- Only Gene Expression features are used. Antibody Capture and other feature
  types are excluded from the RNA expression matrix.
- Counts from all annotated cells belonging to the same treated patient are
  summed first (patient-level pseudobulk); only then is the patient assigned to
  a split. This also keeps a patient represented in more than one library in a
  single partition.
- Healthy-control cells are excluded from the treated-patient response matrix.
  Raw 10x cells without a corresponding outcome-annotated metadata row are
  counted by library and excluded; no patient or response label is inferred.
- Patient pseudobulk counts are normalized per patient with CPM followed by
  natural `log1p`. The 57 treated patients are divided into 70% training, 15%
  internal validation and 15% held-out test, stratified by R/NR outcome.
- This split is internal to GSE267097. It is not an independent external
  validation cohort.

## Output files

Under `data/processed/model_ready/` the workflow writes:

- `GSE325315/cfrna_log1p_cpm.csv.gz`
- `GSE325315/patient_split_manifest.csv`
- `GSE267097/patient_pseudobulk_counts.csv.gz`
- `GSE267097/patient_pseudobulk_log1p_cpm.csv.gz`
- `GSE267097/patient_split_manifest.csv`
- `PREPROCESSING_REPORT.json` and `PREPROCESSING_REPORT.md`

The report records source and output SHA-256 digests, sample/cell coverage,
excluded unannotated raw cells, feature counts, patient counts, split counts and
all preprocessing decisions. Outputs are included in the short-lived GitHub
Actions artifact, not committed as patient-level data to the public repository.

## Reproduction

```bash
python scripts/real_data_intake/preprocess.py --root real-data-intake-output
pytest tests/test_real_cohort_preprocessing.py -q
```

The preprocessing seed is fixed in the script (`20261217`). Patient IDs are
assigned to exactly one partition, and the tests check reproducibility,
exhaustiveness, normalization safeguards, assay separation, the held-out
GSE325315 Cohort 3, patient-level pseudobulk aggregation and exclusion of
unannotated cells.

## Interpretation limits and next gates

These outputs establish traceable, assay-specific inputs and leak-resistant
patient partitioning. They do **not** train or validate a CellForge predictor.
Before model fitting, separately complete source/license and governance review,
prespecify endpoints and feature-selection procedures, compare performance
against appropriate baselines, report confidence intervals and calibration,
and validate on a genuinely independent cohort. The GSE325315 Cohort 3 split is
an internal study holdout; GSE267097's split is also internal to its own study.
No claim of TRL-5 clinical validation is made by this workflow.

## Data sources

- [NCBI GEO GSE325315](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315)
- [NCBI GEO GSE267097](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE267097)
- [Associated study, DOI 10.1158/0008-5472.CAN-25-3596](https://doi.org/10.1158/0008-5472.CAN-25-3596)

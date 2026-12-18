# CellForge real-data reconciliation and preprocessing — 2026-12-18

## Execution evidence

- GEO intake/reconciliation run: [50233903447](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50233903447)
- Assay preprocessing run: [50234520396](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50234520396)
- Intake: 10 default GEO files downloaded; 0 download failures.
- Final preprocessing status: **PARTIAL**. The report explicitly withholds model-training approval and clinical-validation claims.

## Cohort status

| Dataset | Reconciliation | Preprocessing result | Current interpretation |
|---|---|---|---|
| GSE325315 | 91/91 patient/sample mappings passed | 60,708 features; 91 patients; 39 train / 17 internal validation / 35 study-reported Cohort 3 | Pretreatment plasma cfRNA. Cohort 3 is a within-study holdout, not independent multicenter validation. |
| GSE267097 | 57/57 patient outcome mappings passed | Skipped: 10x RAW tar not downloaded in the lightweight PR workflow | Pretreatment PBMC single-cell data. Full patient-level pseudobulk generation is still blocked on the approximately 2.3 GiB raw archive. |
| GSE248835 | 256/256 GEO sample titles matched exactly to matrix columns; 256 unique derived patient keys | 817 author-normalized features; 128 labeled axi-cel patients; 89 train / 20 internal validation / 19 held-out test | Pretreatment tumor NanoString. 58 sustained-response labels, 70 treatment-failure labels and 6 unclassified axi-cel samples; 122 SOC samples kept out of the CAR-T response target. No model fitted. |

## GSE248835 provenance and checksums

Official GEO record: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE248835

| File | SHA-256 |
|---|---|
| GSE248835_Normalized_data.csv.gz | `450e147e6b68e4d2ff3c9f7a97b124cc744e62924bf8842aef41c36179d1b610` |
| GSE248835_series_matrix.txt.gz | `930fc77b761d7275dd94f494a9e053c0c2b0adbcd12e6c1511bf3c3bc47a7b7f` |
| GSE248835_family.soft.gz | `f1c380e1c9654b068adcf39a39287625e9bc4d708d31497eb75deeb8942db65f` |
| patient_outcome_crosswalk.csv | `eb2d79aecb83b18cbd5f2387442eb9dc63939d8f40154bd0afac17aa867fd9e3` |
| axi_cel_labeled_normalized_expression.csv.gz | `3e68475904f8e8a9fcd69da094efdb2f6cc1f2a31ef2f09585ad7f703100d5f8` |
| patient_split_manifest.csv | `6ea5314acbc4092c4043cee430ef25234c445f03a510c61b78f90819542b17d3` |

### GSE248835 endpoint policy

Only pretreatment axi-cel samples are included in the response target. GEO's `ongoing_2grps` values are mapped as:
- `Ongoing` → `sustained_response` (58)
- `Others` → `treatment_failure` (70)
- `Missing` → `unclassified` (6; excluded from supervised analysis)
- SOC arm (122) → retained as a separate comparator; excluded from the axi-cel target.

The full 256-record crosswalk matches GEO titles and matrix columns 1:1. Derived patient identifiers are pseudonymized hashes of the source title's patient key. They are data-join keys, not independent identity verification.

## Explicit non-claims and next gates

- No production model was trained on GSE248835.
- The 128-patient ZUMA-7 split is within one trial; its holdout is not independent external or multicenter validation.
- GSE248835 NanoString features are not compatible with the existing HLA/CAR/antigen feature vector without a separately specified model and task.
- GSE267097 is not fully preprocessed until the raw 10x archive is obtained and pseudobulk preprocessing passes.
- Dataset reuse/licensing/governance review remains required before product training or redistribution.
- No real researchers or research partner environment have yet evaluated CellForge.
- No independent multicenter validation has yet been performed.

This report documents data engineering and provenance only. It does not establish biological, clinical, operational, regulatory, or TRL-5 validity.

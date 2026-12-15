# CellForge real-data intake

This directory stores immutable source snapshots and their provenance. The staged cohorts have different assays, timepoints and endpoints; they are not one interchangeable training table.

## Staged datasets

| Dataset | File records | Feature columns | Current role | Permission |
|---|---:|---:|---|---|
| GSE267097 | 58 | 25 model features after exclusions | Real response research baseline | Internal research-only LOOCV |
| Haradhvala / GSE197268 derivative | 20 | 17 derived features | External validation candidate | Blocked pending label and product mapping |

### GSE267097 research baseline

The paper describes 57 patients. The public derived feature CSV has 58 rows and 58 unique IDs. The source analysis notebook excludes six IDs (Poc-6 through Poc-11); reproducing those exclusions leaves 52 rows, with 38 R and 14 NR.

Run the separate baseline:

```bash
python scripts/train_real_response_baseline.py
```

This produces patient-level leave-one-out internal estimates only. It does not validate the current synthetic CAR/HLA/antigen predictor and is not connected to the production API. Use --save-model only to store a separate research artifact.

### Haradhvala / GSE197268

The GEO series describes 32 patients and 109 sample records; the staged derivative contains only 20 baseline rows. The source literature distinguishes long-term response, relapse and non-response. The derived file's binary R/NR labels therefore require patient-level reconciliation before external-validation scoring. Its Product 0/1 field also needs an auditable mapping.

Do not train on this file or report an external AUC until those gates are passed.

## Additional public cohort registry

See candidate_studies.json for the reviewed candidate list, including GSE325315 (91-patient plasma cfRNA response study), GSE200296 (CRS-associated CD22 CAR-T product expression), GSE269379 (ICANS mechanism), GSE216005 (ICAHT/bone-marrow mechanism), GSE307356 (in-vitro monocyte perturbation) and GSE283351 (small exploratory product cohort).

GSE325315 has two public GEO files identified: a 2.7 MB compressed count matrix and a 6.6 KB Series Matrix. They are not yet staged. Run `python scripts/download_geo325315.py` to download, validate and hash them; the script also exports sample annotations and checks the matrix/metadata sample counts.

Inclusion in the registry is not the same as approval for training. Each cohort needs its own file inventory, hashes, sample-to-patient mapping, endpoint definitions and access review.

## Scientific safeguards

1. Preserve raw source snapshots and their SHA-256 values.
2. Never merge cohorts with different assays or endpoint definitions without a documented harmonization protocol.
3. Keep subject IDs as grouping keys; all splits are patient-level.
4. Fit imputation, scaling, feature selection and model parameters inside each training fold.
5. Keep CRS, ICANS and ICAHT endpoints separate.
6. Do not treat synthetic data as evidence of biological validity.
7. Do not expose research-only outputs as clinical recommendations.

See docs/real-data/CELLFORGE_REAL_DATA_PIPELINE.md and docs/trl/TRL5_ACCEPTANCE_MATRIX.md for the full plan and acceptance gates.

## Provenance

The SHA-256 values and byte counts in manifest.json describe the exact files staged in this branch. The candidate registry records public sources that still require acquisition or review; those files are not claimed to be present in this repository.

# GSE325315 source and provenance

- GEO accession: GSE325315
- Study: Cell-free RNA signatures derived from the tumor microenvironment predict outcomes of CAR-T therapy in large B-cell lymphoma.
- Publication: Loy et al., *Cell Reports Medicine* (2026).
- Upstream repository: https://github.com/conorloy/cfRNA_CAR_T
- Pinned upstream commit: `d77d13bd58171b93383536d457bae50777a0755e`
- Upstream license notice: MIT; copied as `LICENSE` in this directory. Retain the notice and cite the source publication. The underlying GEO material remains subject to its original study/data terms.
- Ingestion date: 2026-12-17

## Files staged in CellForge

| Local file | Source file | Purpose | SHA-256 |
|---|---|---|---|
| `counts_raw_cart_paper.tsv.gz` | `data/counts/counts_raw_cart_paper.tsv.gz` | Raw gene-by-sample cfRNA counts (compressed TSV) | `7e2e0f336dbdb6cc4571444d179e6e67a6ff2b1880b73e7a4b4233a0e1b9b26a` |
| `sample_metadata.tsv` | `data/metadata/sample_metadata.tsv` | Author sample-level cohort, timepoint, response and clinical metadata | `e93660230d96e2004389cc4bfd8f3dbb8e2f7f04a85ae8ea842597b521b6e7d1` |
| `multisource_metadata.tsv` | `data/metadata/multisource_metadata.tsv` | Author metadata across cfRNA and additional sample sources | `9bc5264e017f3704be3f955258a6a79b7d98ff98af52a54aa64ded7a835e0593` |

Upstream Git blob IDs are recorded in `candidate_studies.json`. SHA-256 values are computed over downloaded file bytes, not Git blob identifiers.

## Cohort and endpoint notes

The author metadata has 91 unique cfRNA sample aliases:
- Cohort 1: 28
- Cohort 2: 28
- Cohort 3: 35

The primary source response field has 64 responders (R) and 27 non-responders (NR). The separate `response_pd_new` field has four `UNK` values and must not overwrite the primary response field. Timepoints are 28 leukapheresis and 63 pre-lymphodepletion samples.

The upstream Cohort 3 analysis uses Cohorts 1+2 for training (n=56) and Cohort 3 for a locked holdout (n=35). This is a within-study/institution holdout; it is **not** multi-site external validation.

## CellForge use restrictions

This dataset is **research-only**. Its cfRNA gene-level expression features are not the same modality as the current CellForge HLA/antigen/CAR-type simulation features. Do not directly concatenate it with the synthetic model data, do not promote a model trained on it to production, and do not claim that its performance validates clinical CAR-T decisions.

Before any performance claim, reproduce the upstream preprocessing/normalization and split, then report a separate CellForge research baseline with bootstrap confidence intervals and a label-permutation control. Clinical-use remains disabled.

# Real PBMC cross-study model evaluation — evidence record

**Date:** 2026-12-18  
**Evidence source branch:** `security/stage-9-hardening`  
**Evaluated commit:** `c7f34fa9a75950962bf5bc963e4486f9a76ab545`  
**Workflow run:** [50235597182](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50235597182)  
**Job:** Research-only real cohort external validation  
**Evidence artifact:** [real-cohort-evidence.zip](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50235597182/artifacts/17198574945)  
**Artifact ZIP SHA-256:** `6215273ce95f0a25ed38af97e351a9ee83b4b29e1cf2932e66ab46a59b0598e9`

This record references evidence from a separate branch; it does not merge or import that branch's code into this PR. It is included to maintain an auditable cross-branch project evidence ledger.

## 1. Scope

This is a research-only PBMC immune-cell-composition/pathway model. It is a separate feature track and does **not** validate CellForge v2's HLA-genotype / tumor-surface-antigen / CAR-product predictor or CRS/ICANS/ICAHT outputs.

- Primary source: GSE267097, 57-patient pretreatment peripheral-blood / CAR-T product single-cell study; 51 patients remained after six predefined low-quality exclusions and one complete-case exclusion.
- External source: GSE197268 / Haradhvala et al., a separate GEO study of 32 patients; 20 unique baseline patients remained after feature matching and complete-case requirements.
- The 2025 GSE267097 paper reports 57 DLBCL patients and identifies pretreatment immune-cell and TNF-pathway associations with anti-CD19 CAR-T outcomes.
- The GEO record for GSE197268 describes 32 patients and baseline / post-infusion PBMC and infusion-product samples. The evaluation uses a 20-patient baseline-derived feature subset.

## 2. Locked training/evaluation design

- Primary response label: `response_1m_or_3m` from the source analysis feature table.
- Six low-quality primary IDs (Poc-6 through Poc-11) excluded as in the source analysis; one further row excluded for missing/invalid model features.
- Primary analysis: 51 unique patients (37 R / 14 NR).
- External analysis: 20 unique baseline patients (10 R / 10 NR).
- Feature harmonization uses only overlapping, explicitly named PBMC-derived features. No HLA or tumor surface-antigen fields are inferred.
- Hyperparameter selection, imputation, scaling and feature selection are fitted only on the primary data using nested patient-grouped CV / primary-only search.
- The external cohort is used only for prediction and metric calculation; it is not used to fit the estimator or select its hyperparameters.
- The script records zero exact normalized identifier string collisions, but explicitly states that canonical cross-study identity reconciliation is **not verified**.

## 3. Observed results

| Feature set | Features | Primary nested CV AUC | External AUC (n=20) | 95% bootstrap CI | Balanced accuracy at 0.5 | Sensitivity | Specificity | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Cell frequencies only | 15 | 0.5058 | 0.3400 | 0.10–0.61 | 0.50 | 0.90 | 0.10 | 0.4613 |
| Cell frequencies + TNFA/NFKB CD16-monocyte pathway | 16 | 0.7239 | 0.7300 | 0.48–0.94 | 0.55 | 0.90 | 0.20 | 0.3665 |

The 16-feature result has better ranking performance in this small external set, but the confidence interval includes chance-level discrimination and the 0.5 operating point has very low specificity. It is exploratory evidence, not proof of clinical utility or robust external performance.

## 4. Provenance

The CI report recorded the following exact input hashes:

| Input | SHA-256 |
|---|---|
| GSE267097-derived primary feature table | `0b2bb43a5b1435850b3453b0751622bad922e5b9ef9a987f32ff60f9a2e5efcd` |
| Haradhvala cell-frequency table | `d0466874a6b6714856492a4a20511a7816bb481125b06bbf75915de066154439` |
| Haradhvala cell-group abundance table | `7396ac5a098b52d71faab470745acc1521c5200fe9f453dce0589ba6ef0630ac` |
| Haradhvala myeloid pathway table | `00c1c82ef4ce91961e7767edc080b0ffe56f9057ae2fbb2646d7aaa123ecc493` |

The GitHub source repository had no explicit license identified by the evaluation job. Redistribution is not performed; data-use rights require review before broader use.

## 5. Independence and validation limits

1. GSE267097 and GSE197268 are distinct GEO accessions and studies, and the evaluation is a genuine cross-study prediction exercise. However, the source aliases do not share canonical patient identifiers. Zero string collisions do not prove zero patient overlap. Independence is therefore **not fully verified**.
2. The external sample is only 20 patients from a larger 32-patient study; the reasons for the other records not entering the matched feature set must remain part of the cohort-selection audit.
3. This is a single external cohort, not a multicenter external validation programme. No center-held-out assessment or second independent external site is shown.
4. The feature set is PBMC immune composition/pathway. It is not compatible with the current CellForge v2 input contract and cannot validate the HLA/antigen/CAR response predictor.
5. The AUC interval is wide and crosses 0.5; sensitivity/specificity are unsuitable for clinical interpretation at the fixed 0.5 cut-off.
6. No CRS/ICANS/ICAHT endpoint validation, clinical utility analysis, investigator sign-off, or treatment-decision use is established.

## 6. Gate classification

- **Research-only cross-study performance evaluation for an orthogonal PBMC feature track:** executed.
- **Independent patient identity / study overlap confirmation:** open.
- **Independent multicenter validation:** open.
- **CellForge v2 validation:** not performed / not established.
- **Clinical validity or clinical-use permission:** not established.

The job's successful CI conclusion means the evaluation script completed and generated an evidence artifact. It is not a pass/fail certification of the model's scientific performance.

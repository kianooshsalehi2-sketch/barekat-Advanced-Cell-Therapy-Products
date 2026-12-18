# TRL-5 Gate 1 — Real-data compatibility with legacy CellForge v2
Date: 2026-12-17
Repository: kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products
Status: **BLOCKED — no fully compatible, authorized cohort identified**

## Acceptance criteria
A candidate cohort can be declared compatible only if the same authorized patient-level, prespecified pretreatment specimen has:
- all eight v2 antigen inputs as surface-flow percentage-positive measurements, with assay/protocol and target identity documented;
- sequence-derived dosage (0/1/2) for HLA-A*02:01 and HLA-DRB1*01:01;
- verified actual CAR product/construct and target mapping;
- a linked prespecified response endpoint and assessment day;
- patient/sample/study/center/timepoint provenance and appropriate data-use authorization;
- data steward attestation that cohort identity is independent of training and other validation cohorts.

Different assays or scales (RNA-seq, IHC H-score, MFI, molecules/cell), missing markers, cohort-level aggregates, or guessed patient crosswalks are not acceptable substitutes. No missing-value zero imputation.

## Literature/source screening (leads only; not acquired or authorized)
1. **Penn pan-hematologic CAR-T resource (256 patients, 5 cancer types, 13 trials)** — published 2026-03-09. Its reported modalities include pre-infusion clinical features, flow cytometry on apheresis T cells (17 markers), manufacturing expansion, serum markers and CAR kinetics. This is a valuable access lead for independent response-related research, but the reported feature space is not the v2 tumor-surface eight-antigen panel plus two HLA dosages. Additional materials require a formal request and MTA review. Source: https://www.nature.com/articles/s41551-026-01633-7
2. **LBCL tumor CD19 expression cohort (n=301)** — quantitative CD19 by flow cytometry, IHC and RNA-seq, with patient-level additional data stated to be request-based. It does not report the complete eight-antigen panel or both HLA dosage fields. It is not v2-compatible as published. Source: https://aacrjournals.org/bloodcancerdiscov/article/7/6/940/789641/Tumor-CD19-Expression-Determines-Distinct-Clinical
3. **CD19/CD20/CD22 calibrated flow cohort (n=116)** — uses molecules/cell and a partial antigen panel; no complete v2 input set is established. Scale conversion without validation is disallowed. (Previously inventoried in the project source registry.)
4. Public CAR-T immune-state/PBMC and cfRNA cohorts previously evaluated in CI remain separate model tracks; they do not supply the legacy v2 input schema and are not represented as v2 clinical validation.

## Gate result
- Exact v2 real-data compatibility: **NOT ESTABLISHED**.
- Data permissions / patient-level access: **NOT OBTAINED**.
- Cross-study identity independence attestation: **NOT OBTAINED**.
- The legacy v2 biological feature-design concern (aggregation of maximum expression across unrelated antigens) remains. A complete raw cohort alone does not remedy this; target-specific semantics or a formally versioned successor model are required.

## Work completed for this gate
- Exact schema validator, cohort structural audit CLI, SHA-256 file fingerprinting, and strict no-imputation/assay-scale checks exist in the branch.
- Evaluation harness only runs on authorized external data and canonical legacy artifact hash; it does not assert data permissions or clinical validity.
- Candidate cohorts are catalogued as separate target/assay tracks rather than merged into synthetic or incompatible records.

## Next evidence required
1. Data steward/PI identifies an authorized dataset containing the exact required same-sample fields.
2. Institutional/data-use authorization and secure transfer or controlled enclave access.
3. Data dictionary, assay SOP, construct mapping and endpoint definitions.
4. Cross-cohort identity attestation by authorized steward.
5. Run the existing intake audit and adversarial tests on the acquired file; retain manifest and SHA-256.
6. If no such dataset exists, freeze legacy v2 for research-only use and formally specify a target/construct-specific successor; do not claim TRL-5 clinical validity.

This report is a screening and engineering record, not a clinical validation report. No request has been submitted and no patient-level data have been acquired.

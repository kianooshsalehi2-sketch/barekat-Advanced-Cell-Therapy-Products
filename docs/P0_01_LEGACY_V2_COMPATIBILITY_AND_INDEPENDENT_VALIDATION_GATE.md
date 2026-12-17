# Priority P0-01 — Exact legacy v2 compatibility and independent clinical validation

**Assessment date:** 2026-12-17  
**Branch:** `security/stage-9-hardening`  
**Model:** CellForge response model v2  
**Release status:** `research_only`; no production model

## Decision

Neither requested scientific gate is closed:

1. **Complete real-data compatibility with the current v2 inputs: BLOCKED.**
2. **Independent clinical validation of the current v2 model: NOT PERFORMED.**

No candidate located in the present source review combines, for the same patients and a matched pretreatment tumor specimen, all eight required surface-antigen percentages, both sequence-derived HLA allele dosages, source-verified mapping from an actual clinical CAR construct into the simulator's CARv1/v2/v3 classes, and a linked clinical response endpoint. Patient-level raw files and source permissions for the closest antigen-density cohorts have not been obtained.

This conclusion is not a failure of the intake code. It is the current state of the available evidence and the legacy model's feature design.

## 1. Exact legacy-v2 inputs that now have a fail-closed validator

The legacy v2 intake gate requires all of the following on the same patient and pretreatment tumor sample:

| Input group | Required data | Acceptance rule |
|---|---|---|
| Tumor surface antigen | HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1, CEA | Direct flow cytometry, one documented protocol and percentage-positive scale, finite values 0–100 |
| HLA genotype | HLA-A*02:01, HLA-DRB1*01:01 | Sequence-based genotype typing with dosage 0, 1 or 2; transcript expression is rejected |
| CAR product | Actual product, construct ID, target(s), CARv1/v2/v3 mapping | Mapping status must be source-verified and carry a reference |
| Patient/timepoint | Pseudonymous patient and sample IDs, study, center, disease, pretreatment specimen/timepoint | One prespecified sample per patient; no post-infusion predictor sample |
| Outcome | Binary response, prespecified definition and assessment day | Both classes present; one endpoint definition and assessment day per cohort |

The implementation is in:
- `src/barekat_cell_therapy/ml/clinical_data_contract.py`
- `tests/test_clinical_data_contract.py`
- `scripts/audit_legacy_v2_clinical_cohort.py`

The CLI records SHA-256 fingerprints of supplied cohort CSVs. It checks data completeness and cohort structure only; it does not fit the model or calculate performance metrics. Fixtures in tests are synthetic and are not clinical evidence.

Example, once authorized files exist:

```bash
python scripts/audit_legacy_v2_clinical_cohort.py \
  --development-csv authorized-development-cohort.csv \
  --external-csv authorized-external-cohort.csv \
  --identity-attestation-reference DPO-ATTESTATION-ID \
  --identity-attestation-issuer authorized_data_steward \
  --out reports/v2-clinical-intake-audit.json
```

Even a structurally complete cohort is not automatically suitable for v2: the function reports the known biological feature-design blocker and never marks v2 clinically validated.

## 2. Source-by-source compatibility determination

### A. 2025 calibrated multi-antigen flow cohort — closest antigen-density match

Spiegel et al., *Blood* 146 (2025), abstract 5882, DOI 10.1182/blood-2025-5882:
- 116 unique LBCL patients; 134 biopsies, including 17 paired pre/post samples.
- 75 pretreatment and 59 progression biopsy samples.
- Flow-cytometry outcome analysis in 74 patients.
- Quantitative tumor CD19, CD20 and CD22 by BD Quantibrite, reported in molecules per cell.
- Actual clinical products: 107 axi-cel and 9 liso-cel.

This is the closest currently identified direct tumor-antigen source. It still fails exact v2 compatibility: it contains CD19/CD20 plus CD22, not the other six v2 panel entries; its assay unit is molecules/cell, not v2's percentage-positive scale; it has no v2 HLA dosage matrix; and patient-level data permission/crosswalk is not confirmed.

The same Stanford research network published a 2026 n=301 CD19 cohort. The overlap between the 116-patient abstract cohort and the 301-patient paper is not established. The two sources must not be merged or treated as independent until an authorized identity crosswalk is obtained.

Source: https://scholarship.miami.edu/esploro/outputs/journalArticle/Pre-treatment-CD19-antigen-density-and-multi-antigen/991032905687902976

### B. 2026 CD19 LBCL cohort — larger CD19-only clinical evidence

Corona et al., *Blood Cancer Discovery* 7 (2026), DOI 10.1158/2643-3230.BCD-25-0501:
- 301 LBCL patients with pretreatment tumor CD19 assessed by flow cytometry, IHC and RNA-seq.
- The publication reports an association between flow-measured CD19 level and 1-year PFS.
- Its transcriptomic association was assessed in an external dataset of 1,017 LBCL tumors.

This is evidence for a CD19-specific model track. It does not provide the other seven v2 antigens or the two v2 HLA dosage fields in one matched input table. The external 1,017-patient transcriptomic analysis validates the publication's transcriptomic/pathway association, not the CellForge v2 model or its eight-antigen/HLA input contract. Individual flow/IHC values and sample-outcome crosswalk require the source's data-access process.

Sources:
- https://aacrjournals.org/bloodcancerdiscov/article/7/6/940/789641/Tumor-CD19-Expression-Determines-Distinct-Clinical
- https://pubmed.ncbi.nlm.nih.gov/42671910/

### C. 2022 matched-normal WGS / dbGaP — possible HLA genotyping route, not a compatible cohort

Jain et al., *Blood* 140 (2022), DOI 10.1182/blood.2021015008; dbGaP accession `phs003023.v2.p1`:
- 54 CD19 CAR-T-treated DLBCL patients.
- 108 tumor and matched-germline WGS samples.
- Data are under controlled dbGaP access and require an authorized application/Data Use Certification.

Matched-normal WGS may allow validated germline HLA typing for HLA-A*02:01 and HLA-DRB1*01:01, subject to access, read coverage and method validation. The separate HLA-loss analysis in 54 patients reports allele-specific tumor HLA class-I loss; that is a somatic tumor feature and **not** the same variable as germline HLA-A*02:01 or HLA-DRB1*01:01 dosage.

This cohort contains no complete eight-antigen surface-flow panel and has not been linked to the 116- or 301-patient flow cohorts. It cannot supply or validate v2 by itself.

Sources:
- https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/study.cgi?study_id=phs003023.v2.p1
- https://pmc.ncbi.nlm.nih.gov/articles/PMC9353150/
- https://ashpublications.org/blood/article/142/Supplement%201/4362/500377/Clinical-Impact-of-Neoantigen-Burden-and-HLA-Loss

### D. 2026 BCMA RRMM cohort — separate indication and target

Rana et al., *Blood Cancer Journal* (2026), DOI 10.1038/s41408-026-01474-2:
- 76 RRMM patients; baseline BCMA measurement in 70.
- Baseline flow-cytometry normalized MFI and IHC H-score are different measurement scales and were poorly concordant.
- Single-center; data are available by reasonable request.

This is a BCMA-specific RRMM track, not an LBCL/CD19 cohort and not v2-compatible.

Source: https://www.nature.com/articles/s41408-026-01474-2

## 3. A legacy-model semantic blocker remains even if a complete table is found

The existing v2 feature engineering takes `max_expression` across eight unrelated antigens, then interacts that maximum with a generic CAR efficacy constant. For a conventional single-target CAR, the maximum may be driven by a non-cognate antigen that the CAR construct does not recognize. The model also has no explicit target-specific response term. This is not a defensible biological abstraction for ordinary surface-antigen CAR recognition.

The historical v2 artifact was trained on synthetic simulator data, including an earlier generic HLA response bonus. The simulator and future synthetic-label generator have been corrected to remove that blanket bonus, but this does not rewrite the saved v2 artifact. Exact schema completion alone cannot remove the legacy artifact's synthetic training bias or validate its feature semantics.

A clinically defensible path therefore requires a new versioned, target/construct-specific model, or a formally justified and clinically reviewed redesign of v2. This must not be done by relabelling a CD19-only or BCMA-only cohort as a complete eight-antigen panel.

## 4. Independent validation protocol for the current model, if a valid locked cohort becomes available

Before external evaluation:
1. Freeze the exact model artifact checksum, preprocessing, threshold, feature order and analysis plan.
2. Acquire authorized patient-level data and full data dictionaries from the development and external sources.
3. Confirm matched assay method, units, protocol, product/construct, indication, sample timepoint and endpoint definition.
4. Obtain an authorized data-steward attestation or approved crosswalk showing that study-local IDs do not conceal repeated participants.
5. Keep the external cohort untouched until all model and analysis decisions are frozen.
6. Evaluate discrimination (ROC-AUC and PR-AUC as appropriate), calibration (intercept/slope and Brier score), sensitivity/specificity at a prespecified threshold, confidence intervals, missingness and clinically relevant subgroups.
7. Have the analysis independently reviewed by a clinical CAR-T specialist and statistician.

The new validator explicitly does not authenticate a data-steward attestation or calculate metrics. The evaluation remains blocked until source-approved patient-level files and verifiable independence evidence are present.

## 5. Current gate status

| Gate | Status |
|---|---|
| Define exact v2 real-data intake contract | Implemented |
| Reject missing antigen or HLA inputs | Implemented in inference and intake gate |
| Reject RNA/IHC/molecules-per-cell values as v2 percentage features | Implemented |
| Require verified real-product-to-CAR-class mapping | Implemented in intake gate |
| Identify a complete exact v2-compatible clinical cohort | **Not found** |
| Acquire authorized complete v2-compatible patient-level data | **Not acquired** |
| Prove independent development/external cohort identity | **Not established** |
| Run locked external validation of current v2 on real patient data | **Not performed** |
| Validate legacy v2 biological feature semantics | **Not established; max-antigen aggregation remains a blocker** |
| Permit clinical use or treatment decision support | **No — v2 remains research_only** |

No dataset has been downloaded or relabelled as a complete v2-compatible cohort. No controlled-access request has been submitted, no institutional permission is recorded, no patient-level external validation has been run, and no clinical-use claim is made.

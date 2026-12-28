# P0-01 Remediation — v2 Compatibility and Independent Clinical Validation

**Date:** 2026-12-17  
**Branch:** `security/stage-9-hardening`  
**Model under review:** CellForge response model v2  
**Release status:** `research_only`; production version remains null

## Executive determination

The requested two gates cannot honestly be marked complete with the data currently available:

1. **Complete real-data compatibility with the current v2 input schema: not established.**
2. **Independent clinical validation of v2: not performed and not evidenced.**

This is not a CI failure. It is a scientific/data-availability failure. No dataset currently identified contains, for the same patients and pre-treatment timepoint, all eight required calibrated tumor surface-antigen percentages, both allele-specific HLA genotype/dosage values, a clinical CAR product mapping to the synthetic `CARv1/v2/v3` values, and a response endpoint.

The existing GSE325315 cfRNA cohort, GSE267097 / Haradhvala PBMC cohorts, GSE273170 single-cell/immune-state cohort, and BCMA single-cell sources do not satisfy that schema. They must not be relabelled, imputed or merged into v2 inputs.

## Code defects addressed by this remediation

### 1. Missing inputs no longer become zero measurements

Previously, `features_from_patient` silently filled omitted tumor-antigen and HLA fields with zero. This confounded “not measured” with “measured zero” and could create fabricated feature values.

The inference contract is being hardened so that v2 inference requires all eight antigen inputs and both HLA dosage inputs. Model feature-vector construction also rejects missing model columns instead of inserting zeros.

### 2. HLA no longer receives an unsubstantiated heuristic boost

The simulator previously increased response probability using fixed positive coefficients for HLA-A*02:01 and HLA-DRB1*01:01. That is not a general mechanism for conventional antibody-derived, surface-antigen CAR recognition. Conventional CARs bind native cell-surface targets; HLA restriction belongs to TCR-mediated recognition or a distinct, explicitly specified biology.

The heuristic simulation path therefore does not add an HLA response bonus. The synthetic training-data generator has also been corrected so future simulated response labels do not contain the generic HLA bonus. **Important:** the already existing v2 model artifact was trained on an earlier synthetic generator version that did include this bonus. Changing the generator does not alter coefficients inside that historical artifact; v2 remains locked to research-only and is not scientifically repaired by this change. A new model must be trained and independently validated under a new versioned feature/endpoint contract.

## Why v2 cannot be repaired by simple feature mapping

The present v2 schema mixes:
- eight unrelated antigen percentages into a single maximum-expression feature, regardless of the actual CAR target;
- HLA allele dosage despite no established general mechanistic link to conventional surface-antigen CAR recognition;
- generic CARv1/v2/v3 labels and hard-coded efficacy constants rather than actual product/construct identities;
- synthetic training labels generated from the same simulator assumptions, including the historical generic HLA bonus in the existing v2 artifact.

Consequently, a public CD19-only cohort cannot supply the absent seven antigen measurements; RNA-seq cannot be substituted for calibrated surface-protein flow cytometry; and HLA transcript abundance cannot be substituted for genotype. A compatible future model requires a versioned, target-specific feature schema and real patient-level endpoint linkage. It must not be presented as a revalidated v2.

## Target-specific successor intake contract implemented

A strict intake contract is added for a separate **CD19 surface-expression research track**, not for v2. It requires one pseudonymized pre-treatment tumor sample per patient, quantitative flow-cytometry CD19 values with the source's explicit measurement unit and protocol, actual clinical CAR product identity, study/center identifiers and a defined response endpoint/timepoint. The validator requires one consistent explicit unit within each cohort and exact unit agreement across cohorts; it does not assume the 2026 publication used percent-positive values.

The validator rejects:
- RNA-seq or IHC values used as flow-cytometry values;
- post-infusion samples and mixed pre-treatment collection timepoints;
- generic CARv1/v2/v3 simulator labels;
- missing measurements, repeated patient rows, inconsistent source-defined units or assay protocols, and undefined endpoints;
- external cohorts that share direct patient identifiers, source studies or centers with development data.

The validator also requires the same source-defined unit and documented assay protocol across cohorts. A zero direct ID overlap is not proof of no shared participants when studies use local pseudonyms; an approved cross-study identity crosswalk is still required.

The validator checks schema eligibility only. It does not fit a model, calculate validation metrics, grant data permission or establish clinical validity. Its tests use synthetic schema fixtures strictly to test rejection/acceptance logic; they are not clinical evidence.

A CLI is provided at `scripts/audit_clinical_cohort_intake.py` for two authorized patient-level CSVs once such files have legitimately been obtained.

## Evidence-based external clinical datasets — distinct model tracks

### CD19 target-specific signal

Corona et al. report a 301-patient LBCL cohort treated with CD19-directed CAR-T and centralized pre-treatment CD19 assessment by flow cytometry, IHC and RNA-seq. The abstract reports 1-year PFS differences by CD19 flow-expression group. This is relevant evidence for a **CD19-specific** target-antigen model, not an eight-antigen/HLA v2 dataset.

- DOI: 10.1158/2643-3230.BCD-25-0501
- Public article record: https://pubmed.ncbi.nlm.nih.gov/42671910/
- The 2026 publication's data-availability statement says other supporting data are available from the corresponding author on reasonable request and institutional approval. The exact numerical FC unit, patient-level flow values and sample-to-outcome crosswalk still need to be verified from an authorized data dictionary. Public processed RNA/WES supplements are not the same as those FC values and cannot be silently promoted to surface-expression features.

### Independent BCMA clinical prediction evidence

Gagelmann et al. developed the MyCARe model in 136 European patients and externally evaluated it in 133 US patients with BCMA-directed CAR-T. Its predictors include extramedullary disease / plasma-cell leukemia, lenalidomide refractoriness, high-risk cytogenetics and ferritin. The paper reports external validation across those independent cohorts.

- DOI: 10.1200/JCO.23.02232
- PubMed: https://pubmed.ncbi.nlm.nih.gov/38358946/
- This validates the published MyCARe model in its own BCMA population; it does **not** validate CellForge v2 and its features are not the v2 antigen/HLA schema.
- The publication's data-sharing route is reasonable request to the corresponding author; individual-level reuse is not assumed to be public.

### Independent CAR product phenotype cohort

Budka et al. report 580 axi-cel discovery patients and an independent 203-patient validation cohort, focused on CAR-T infusion-product phenotype and outcomes.

- DOI: 10.1038/s41591-026-04707-w
- https://www.nature.com/articles/s41591-026-04707-w
- This is a separate product-phenotype model track, not v2-compatible tumor-antigen/HLA data. Access to individual-level data is subject to the published researcher-request process.

### BCMA antigen-density cohort — single-center candidate

Rana et al., *Blood Cancer Journal* (2026), DOI 10.1038/s41408-026-01474-2, report a single-center Stanford cohort of 76 RRMM patients with BCMA measurements at baseline and/or relapse. Baseline BCMA was available in 70 patients using flow cytometry, IHC, or both; normalized flow MFI and IHC H-score were not concordant. Higher baseline flow BCMA was associated with deeper response and longer TTP in the source analysis. The data are available on reasonable request to the corresponding author.

- https://www.nature.com/articles/s41408-026-01474-2
- This is a strong candidate for a separate BCMA-specific RRMM research track, not a v2-compatible dataset and not independent external validation: it is single-center, and flow and IHC measurements must remain separate. No patient-level data or permission has been obtained.

## Required next external inputs

The following cannot be manufactured by engineering:
1. A source-approved, pseudonymized patient-level dataset with quantitative pre-treatment CD19 surface flow measurements, actual product identity and linked outcomes; or a complete, assay-matched eight-antigen/HLA cohort if v2 is retained unchanged.
2. A second independent study/center cohort with the same target, assay units, timepoint, product scope and response definition.
3. Written data-use permission, ethics/governance approvals where required, a data dictionary and an approved statistician-led analysis plan.
4. Independent clinical review of endpoint definitions, confounders, missingness and calibration.

## Gate status

| Gate | Decision |
|---|---|
| Prevent missing-value-to-zero inference | Remediated in code; CI required |
| Remove generic HLA bonus from current heuristic and future synthetic labels | Remediated in code; CI required |
| Remove historical synthetic HLA association from existing v2 artifact | **NOT DONE — requires new versioned model trained on valid real data; existing v2 remains locked** |
| Current v2 exact real-data compatibility | **BLOCKED — no exact feature-compatible cohort** |
| CD19 target-specific intake validator | Implemented; schema-only tests |
| Independent cohort structural checks | Implemented; schema-only tests |
| Independent clinical validation of v2 | **BLOCKED — no compatible external patient-level cohort / validation execution** |
| Clinical use / production | **PROHIBITED — v2 remains research_only** |

No model should be promoted, clinically deployed or described as independently validated until these gates are satisfied with authorized patient-level evidence.

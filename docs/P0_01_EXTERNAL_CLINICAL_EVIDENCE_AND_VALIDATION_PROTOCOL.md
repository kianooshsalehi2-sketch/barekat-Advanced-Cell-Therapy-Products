# External clinical CAR-T evidence — what can and cannot validate CellForge v2

**Assessment date:** 2026-12-17  
**Scope:** independent clinical cohorts, model compatibility, and legitimate data acquisition routes.

## Decision

Independent clinical validation of a published model is not the same as independent clinical validation of CellForge. Existing CAR-T publications demonstrate that real, externally validated models can be developed, but their feature contracts are not the current CellForge v2 contract. They are candidate baselines or separate model tracks only.

## 1. CD19 antigen evidence in LBCL

Shah et al. / Corona et al., *Blood Cancer Discovery* (2026), DOI 10.1158/2643-3230.BCD-25-0501, report 301 LBCL patients with pretreatment tumor CD19 assessed by flow cytometry, IHC and RNA-seq. Pretreatment flow-cytometry CD19 groups were associated with 1-year PFS after axi-cel or liso-cel. The publication also reports a transcriptomic external validation in 1,017 LBCL tumors, but that external analysis supports the tumor inflammatory/pathway association; it is not automatically an external validation of a CellForge predictor.

Sources:
- https://pubmed.ncbi.nlm.nih.gov/42671910/
- https://aacrjournals.org/bloodcancerdiscov/article/7/6/940/789641/Tumor-CD19-Expression-Determines-Distinct-Clinical

**CellForge relevance:** best current route for a single-target CD19 surface measurement track. This cohort does not supply the other seven v2 antigen fields or the v2 HLA dosage/product schema. The presence of several assays does not justify converting RNA-seq or IHC into flow-cytometry percentage values. Individual-level FC/IHC values, sample/outcome crosswalk and use permission remain to be verified with the corresponding author and institution before receiving any data.

## 2. External validation of an established BCMA model

Gagelmann et al., *Journal of Clinical Oncology* (2024), DOI 10.1200/JCO.23.02232, developed the MyCARe score in 136 European patients with relapsed/refractory multiple myeloma treated with BCMA-directed CAR-T and evaluated it in an independent US cohort of 133 patients. The predictors are clinical/biological variables such as extramedullary disease or plasma-cell leukemia, lenalidomide refractoriness, high-risk cytogenetics and ferritin.

Source:
- https://pmc.ncbi.nlm.nih.gov/articles/PMC11095856/

**CellForge relevance:** useful benchmark and potential starting point for a separately versioned BCMA-specific model, subject to data dictionary and access checks. It is not a validation dataset for LBCL CD19 v2; indication, CAR target and feature schema differ. A replication would need author-approved patient-level data and a prespecified protocol.

## 3. Multicentre external validation of an inflammatory-risk model

Salles et al., *Nature Medicine* (2025), DOI 10.1038/s41591-025-03532-x, developed InflaMix using 149 NHL CAR-T patients and reported assessment in three independent cohorts totaling 688 patients. It uses pre-infusion laboratory and cytokine measures (14-marker model, with a practical six-lab subset), not tumor-antigen density or HLA genotype.

Sources:
- https://www.nature.com/articles/s41591-025-03532-x
- https://pmc.ncbi.nlm.nih.gov/articles/PMC12003198/

**CellForge relevance:** a distinct host-inflammatory-risk research track; potentially useful for separate toxicity or risk-stratification work once source variables/endpoints, model implementation and data permissions are verified. It cannot be used to claim that v2 is validated, and its outcomes must not be conflated with CRS/ICANS/ICAHT labels unless the exact endpoints and definitions match.

## 4. What is required to validate v2 itself

The current v2 schema requires, for the same patient and pre-treatment specimen:
- quantitative, assay-defined surface measurements for HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1 and CEA;
- allele-specific HLA-A*02:01 and HLA-DRB1*01:01 genotyping/dosage (not HLA transcript expression);
- an actual CAR product/construct and target mapping that justifies each model field (not simulator labels CARv1/v2/v3);
- a consistently defined patient-level response endpoint and assessment time.

No candidate in the current inventory has been shown to contain this complete matched feature/outcome contract. A CD19-only source can support only a new target-specific model version; a BCMA cohort is a different disease/target model; cfRNA/PBMC/single-cell sources remain separate assay-specific tracks.

## 5. Independent validation protocol for a successor model

Before fitting:
1. Freeze the model version, target, indication, product scope, assay type/units, sample timepoint and response definition.
2. Obtain two source-approved patient-level cohorts with full pseudonymous sample/outcome mapping.
3. Fit preprocessing, feature selection, imputation (only where prespecified), and tuning on development data only.
4. Lock the external cohort until the model and analysis plan are frozen.
5. Check patient and center independence, repeated samples, missingness, class balance, endpoint censoring and confounders.
6. Report ROC-AUC with confidence intervals, PR-AUC where imbalance warrants, calibration intercept/slope and Brier score, sensitivity/specificity at a prespecified threshold, subgroup performance, and decision-curve/clinical utility only where clinically appropriate.
7. Perform independent statistical/clinical review and maintain full provenance, permissions and reproducibility evidence.

The intake CLI `scripts/audit_clinical_cohort_intake.py` currently checks the strict CD19 FC single-target subset of these requirements and writes SHA-256 fingerprints of supplied CSV files. It does not train a model or claim validation.

## Gate status

| Item | Status |
|---|---|
| Identify real CAR-T cohorts/models with published independent validation | Identified as separate tracks |
| Demonstrate v2 feature compatibility from those sources | Not established |
| Obtain exact v2-compatible individual patient data | Not obtained |
| Obtain institutional/data-holder approval | Not obtained |
| Run a locked external validation of CellForge v2 | Not performed |
| Validate a successor CD19/BCMA/inflammatory model | Not performed; intake/plan only |
| Promote v2 to production or clinical use | Blocked; v2 remains `research_only` |

This document is an evidence map, not a claim that data have been acquired or that CellForge has passed clinical validation.

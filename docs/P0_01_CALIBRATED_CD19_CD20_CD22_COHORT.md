# Calibrated CD19/CD20/CD22 flow-cytometry cohort — candidate screening

**Source:** Spiegel et al., *Blood* 146 (2025), abstract 5882  
**DOI:** 10.1182/blood-2025-5882  
**Record:** https://scholarship.miami.edu/esploro/outputs/journalArticle/Pre-treatment-CD19-antigen-density-and-multi-antigen/991032905687902976  
**Publication date:** 2025-11-03

## Cohort and measurements

The abstract reports 116 unique patients with relapsed/refractory LBCL treated with commercial CD19-directed CAR-T at Stanford between January 2018 and December 2024. The cohort has 134 biopsy samples: 75 pre-CAR-T, 59 at progression and 17 paired pre/post samples. The reported clinical-outcome analysis of pre-treatment CD19 antigen density includes 74 patients.

A 10-color tumor flow-cytometry panel with BD Quantibrite calibrated fluorochrome beads was used to quantify CD19, CD20 and CD22 as molecules per cell. The abstract reports these pre-treatment medians:
- CD19: 5,493 molecules/cell
- CD20: 16,286 molecules/cell
- CD22: 6,019 molecules/cell

The treatment mix was 107 axi-cel and 9 liso-cel. The abstract reports outcome signals for response/progression and PFS; some effect estimates were borderline in univariate regression, while the prespecified/external validation status is not reported. This is a conference abstract, not a fully inspected patient-level dataset or external validation report.

## Relevance to CellForge

This is currently one of the most directly relevant identified assay-specific sources for a **three-antigen calibrated surface-density model track**. It is substantially closer to tumor antigen input than cfRNA/PBMC data because CD19, CD20 and CD22 were measured on tumor material using calibrated flow cytometry and a molecules-per-cell scale.

It still does **not** make current CellForge v2 compatible:
- v2 requires HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1 and CEA; this abstract supplies only CD19, CD20 and CD22.
- v2 requires HLA-A*02:01 and HLA-DRB1*01:01 genotype/dosage; this abstract does not report those variables.
- v2 uses generic simulator categories CARv1/v2/v3 rather than actual product/construct metadata.
- This abstract's data is a single-center Stanford cohort and cannot be called multicenter external validation.

## Critical overlap check

The same research network has a 2026 n=301 LBCL CD19 cohort publication with pretreatment flow/IHC/RNA-seq analyses. The overlap between the n=116 multi-antigen abstract and the n=301 publication is not established from the public abstract record. Therefore:
- do not combine the two cohorts as if independent;
- do not use one as an external holdout for the other;
- obtain a source-approved crosswalk or written confirmation of participant independence before splitting or merging;
- check product, sample date, biopsy and patient-level outcome mapping.

## Access status

The public record is a one-page abstract. It does not expose a downloadable patient-level feature/outcome matrix or a clear patient-level data-use statement. Data access and permitted use must be confirmed with the research team/institution. No data request has been sent and no patient-level data have been acquired by CellForge.

## Decision

**Candidate for a versioned CD19/CD20/CD22 molecules-per-cell research model only.** It is not a v2 training/validation cohort and not an independent multicenter holdout. The machine-readable record is under `cd19_cd20_cd22_calibrated_flow_multiantigen` in `data/real/model_feature_contracts.json`.

A separate model should be designed around measured target antigens and actual clinical product mapping, with source-defined response endpoints. Do not infer the missing five v2 antigens or HLA genotype.

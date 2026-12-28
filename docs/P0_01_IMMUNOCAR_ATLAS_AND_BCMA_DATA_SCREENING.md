# P0-01 Supplemental Dataset Screening — ImmunoCAR Atlas, GSE273170, GSE298011/12

**Product:** CellForge
**Assessment date:** 2026-12-17
**Branch:** security/stage-9-hardening
**Purpose:** identify high-overlap patient-derived CAR-T datasets for separate assay-compatible research tracks; this document does not assert direct v2 compatibility.

## Executive decision

The sources below are strong candidates for exploratory patient-derived immune-state or CAR-product phenotype tracks. None can be assumed to provide the current CellForge v2 contract (eight calibrated tumor surface-antigen percentages, two HLA allele dosage fields, a product-specific CAR identity, and response labels paired at the patient/timepoint level).

Keep the source assay and modeling track explicit. Do not infer HLA genotype from RNA expression, calibrated surface protein density from transcript abundance, or mix tumor RNA, PBMC, infusion-product, and CSF modalities into a common feature matrix without a prespecified assay bridge.

## Candidate matrix

| Candidate | Publicly described cohort/content | Potential track | Compatibility with v2 | Immediate decision |
|---|---|---|---|---|
| ImmunoCAR Atlas | Curated multi-study single-cell CAR-T resource; website reports 43 datasets, ~5.7M cells, responder/non-responder metadata, cancer/therapy/tissue/timepoint fields | Harmonized immune-state response hypothesis discovery; dataset-stratified meta-analysis | Not exact: cross-study assay and cohort heterogeneity; cell-level observations are not patient-level independent samples; no guarantee of full eight-antigen/HLA/product contract | Prioritize catalogue export and study-level screening; define patient as statistical unit; retain study-level holdout |
| GSE273170 | 50 LBCL patients treated with axi-cel; serial blood from apheresis through post-infusion; scRNA-seq/scTCR-seq, flow cytometry, CyTOF; response association | Baseline immune-state and infusion-product phenotype research | Not exact; no demonstrated full tumor surface-antigen panel or v2 HLA dosage matrix | Prioritize separate baseline immune-state model; audit sample/patient/timepoint/outcome crosswalk and public vs controlled raw data |
| GSE298011 | Real-world MM cohort N=39 ide-cel/cilta-cel; GEO RNA-seq samples include flow-sorted T-cell subsets and CAR+/- compartments | CAR-product phenotype / expansion research | Not exact; RNA-seq subset and small GEO sample count are not a full patient-level clinical feature/outcome matrix | Screen sample metadata and publication supplements; avoid extrapolating cohort N=39 to number of public GEO samples |
| GSE298012 | Same study family; scRNA-seq from PBMC and CSF, including samples linked to neurotoxicity | Exploratory immune-state and neurotoxicity mechanism | Not a suitable standalone ICANS outcome classifier; subset-specific sampling, likely no balanced case/control representation | Mechanistic exploratory track only; map patient identity and clinical endpoint before modeling |

## Screening criteria for a dataset to enter a research pipeline

1. **Patient-level grain:** record patient, sample, assay, timepoint, indication, CAR product/target, response endpoint and source cohort. Cell-level rows must be aggregated or modeled with patient-aware hierarchical/statistical methods.
2. **Endpoint clarity:** define response (e.g. CR/PR vs SD/PD) and time horizon from source paper; don't harmonize incompatible labels by assumption.
3. **Leakage control:** all samples from a patient stay in one fold; use study-level or center-level holdout for external validation when possible.
4. **Assay contract:** keep scRNA, bulk RNA, flow, CyTOF, IHC, WES/HLA genotype and CAR product measurements as separate tracks until a justified calibration/bridge is validated.
5. **Source integrity:** record accession, publication, download URI, download date, exact file SHA-256, license/terms and processing code version; public accessibility is not by itself permission to redistribute.
6. **Clinical governance:** research-only; no treatment recommendation, patient-specific diagnosis or clinical claims.

## Evidence references

- ImmunoCAR Atlas website: https://car-t-atlas.igib.res.in/
- Atlas help and data-description documentation: https://car-t-atlas.igib.res.in/help
- GSE273170 GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE273170
- GSE273170 publication full text: https://pmc.ncbi.nlm.nih.gov/articles/PMC11952007/
- GSE298011 GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE298011
- GSE298012 GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE298012
- BCMA real-world study full text/data availability: https://pmc.ncbi.nlm.nih.gov/articles/PMC12229333/

## Gate

**Direct v2 compatibility remains NOT CLOSED.** This screening supports creation of distinct research tracks only. The next implementation gate is catalogue and metadata extraction, sample/patient/timepoint audit, permission/terms review, then an assay-specific feature contract and reproducible pipeline with patient-/study-aware validation.

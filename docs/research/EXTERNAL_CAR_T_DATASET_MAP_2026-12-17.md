# External CAR-T cohort and modality map

**Review date:** 17 December 2026  
**Purpose:** research-data routing and TRL-5 cohort selection.  
**Safety boundary:** metadata discovery only; no clinical-use authorization, no production model promotion, and no patient-level data request has been sent unless the registry explicitly says otherwise.

## Executive decision

The current repository contains **one direct, modality-matched pre-infusion plasma cfRNA CAR-T response cohort**: GSE325315 (91 patients with LBCL treated with axi-cel). It is split into discovery cohorts 1+2 (n=56) and a locked same-institution Cohort 3 holdout (n=35). CellForge's holdout result is weak and non-promotable: ROC-AUC 0.616 (95% patient-bootstrap CI 0.404–0.808), balanced accuracy 0.52, sensitivity 0.84 and specificity 0.20.

A final journal article for this same GSE325315 source was published on **18 March 2026**, DOI 10.1016/j.xcrm.2026.103176. The authors report median test AUC 0.73 across 101 Monte Carlo iterations for their LN-archetype cfRNA signature. That is an author-reported result within the same study, not a second cohort, not a multicenter external validation estimate, and not directly comparable to CellForge's locked 35-patient holdout. The article date and both metric definitions are kept distinct in the registry.

The other sources below are valuable for mechanism, cellular-state, product or toxicity research, but are **not interchangeable** with pretreatment plasma cfRNA. Do not combine specimens, repeated timepoints, GEO sample records, cells or assay libraries as if each were a unique patient.

## Cohort and modality matrix

| Source | Patients | Samples / records | Assay and timepoint | Access / use boundary |
|---|---:|---:|---|---|
| GSE325315 | 91 | 91 GEO libraries; Cohorts 28/28/35 | Pretreatment plasma cfRNA; axi-cel LBCL; binary PET response | Public processed matrices and author metadata are staged. Only direct cfRNA response cohort; Cohort 3 is same-institution holdout, not multicenter external validation. |
| GSE267097 | 52 after source exclusions | Derived table 58 rows before six source exclusions | Pretreatment PBMC cell-composition / immune-state features | Public derived cohort; internal LOPO only. Not cfRNA. |
| GSE290722 | 29 patients with outcome consent | 32 baseline patient aliases; 156,548 baseline cells | Baseline PBMC single-cell RNA; response groups LtR/R/NR | Source-specific semantics: R means relapsed, not responder. Single-cell/PBMC, not plasma cfRNA. |
| Rejeski T-ICAHT | Development n=744 across 4 centers; 3 external cohorts total n=599 | Longitudinal platelet observations; exact row counts/data package not yet received | Platelet time series, early/late T-ICAHT | Highest-priority request-only source for algorithm/source concordance and separate external grading validation. Requires author request, IRB/ethics and institutional approval. Keep development and each external cohort separate. |
| Rade BCMA atlas | 61 RRMM patients | 135 longitudinal blood specimens; linked GSE234261 is a related subset | Single-cell GEX/ADT and immune profiling across ide-cel/cilta-cel | Open Zenodo package, about 25.9 GB; not yet ingested. TCR/BCR clone sequence details removed/pseudonymized for privacy. BCMA/MM cellular research, not cfRNA. |
| Maura BCMA resistance | 102 RRMM patients | 114 WGS and 10 WES samples; scRNA-seq in 16 patients | Bone-marrow plasma-cell WGS/WES and scRNA-seq | Controlled access through genomic repositories/institutional review. 77 received CAR-T, 26 TCE; one patient appears in both sequential treatment groups. Mechanistic resistance research only. |
| Hosoya liquid biopsy | 64 MM patients overall; BCMA CAR-T subgroup n=36 | 412 specimens overall | Plasma ctDNA / CAR-cfDNA (DNA), serial post-infusion MRD/relapse monitoring | Processed source data/Figshare available; raw genomic data protected by consent/review. DNA is not cfRNA; post-infusion monitoring is not pretreatment prediction. |
| Atanackovic BCMA biomonitoring | 39 MM patients | Only 5 selected GEO records (GSE298011 n=3; GSE298012 n=2) | Post-infusion sorted CAR-T T-cell RNA-seq and selected CSF/PBMC scRNA-seq | Clinical cohort is larger than the public GEO molecular subset. Additional participant-level data request-only. Not plasma cfRNA. |
| GSE290061 | 3 MM patients | 22 GEO assay/timepoint records | Single-cell RNA-seq and TCR-seq from infusion product, BM and PB | Public GEO/SRA, but n=3 is mechanistic only. 22 records are repeated assays/timepoints, not 22 patients. |
| EGA CD19 CAR-T infusion product | Patient count not established by the repository record | 59 full-transcriptome product sample records; linked 24+24 sample datasets | Single-cell RNA-seq of CD19 CAR-T infusion product | Controlled EGA access. Primary dataset EGAD50000000201 uses DAC EGAC00001002990; linked targeted-sequencing dataset EGAD00001006327 uses DAC EGAC00001001685. Do not sum linked records as unique patients. Product cells are not plasma or tumour samples. |
| JCI207142-WRS | 41 anonymous ordered rows in supporting table | 41 ordered values | Post-infusion plasma WRS/IL-6 with source CRS/ICANS grades | No patient/center crosswalk. Useful for aggregate mechanistic review only; never join by row order to patient profiles. Not pre-infusion response. |
| GSE200296 | 43 | 794 probes | CD22 CAR-T product NanoString; 40 CRS vs 3 no-CRS | Public assay but extreme endpoint imbalance; exploratory only, not a balanced external toxicity validator. |
| de Boer Dutch CD19/axi-cel | 245 across 7 centers | Row-level access and day-level platelet series unverified | Clinical hematotoxicity/late neutropenia | Candidate for separate CD19/LBCL clinical hematotoxicity track. Do not call T-ICAHT validation until patient-level platelet time series are confirmed. |
| Cell Therapy Consortium late cytopenia | 444 across 8 centers; 307 with complete hematology data | Intermittent landmark CBC data | Late neutropenic ICAHT / overall cytopenia | Authors state granular platelet data insufficient for thrombocytopenic ICAHT. Not T-ICAHT validation. |
| CHU Rennes ICAHT | 169 adults | At least 2 blood tests/month for at least 90 days | Published analysis emphasizes ANC-based ICAHT and ASTCT CRS/ICANS | Data request-only; platelet values/units/day-relative series unconfirmed. |
| Irajizad proteomics preprint | 98: discovery 39 and test 59 | Proteomic panel | Pre-infusion plasma (MD Anderson) and serum (Moffitt) proteomics; grade ≥2 CRS/ICANS | Preprint; authors' external AUCs are not CellForge results. Plasma/serum and site shift; raw matrix request-only. Not cfRNA or ICAHT. |

## Guardrails for downstream analysis

1. **Keep the direct response validation gate blocked.** No second independent, patient-level, pre-infusion plasma cfRNA CAR-T response cohort with compatible LBCL outcome labels and verified access has been identified in this review.
2. **Do not convert modality labels.** PBMC scRNA-seq, tumour tissue RNA, CAR-T infusion-product RNA, plasma miRNA, ctDNA/CAR-cfDNA and plasma cfRNA have different biological compartments and measurement processes.
3. **Do not inflate sample size.** Repeated specimens, GEO GSM records, assay libraries, cells, WGS/WES samples and linked GEO/EGA accessions are not independent patients. Use patient IDs and cluster repeated measurements at the patient level.
4. **Do not pool diseases or targets.** BCMA-targeted myeloma does not become a CD19 LBCL cohort because both use CAR-T.
5. **Do not infer access.** “Public article,” “reasonable request,” or an accession listed in a paper does not mean data are already acquired by CellForge.
6. **Keep author-reported results separate.** A paper's AUC is not a CellForge metric, and a same-study split is not an independent multicenter cohort.

## Current decision

`RESPONSE_EXTERNAL_VALIDATION = BLOCKED`  
`TOXICITY_COHORTS = PARTIAL`

The new BCMA, cell-product, ctDNA and cellular datasets expand mechanistic research options but do not close either TRL-5 validation gate.

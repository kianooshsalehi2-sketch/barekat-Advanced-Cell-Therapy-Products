# External CAR-T cohort expansion register

**Purpose:** identify data that could improve generalization testing after the
current exploratory baselines failed to demonstrate predictive skill. This is
a qualification register, not permission to merge all sources into one model.
Each study needs its own patient-level provenance, endpoint definition, assay
harmonization, privacy/license review, and overlap check before use.

## Current baseline cohorts

- **GSE325315:** pretreatment plasma cfRNA, 91 patients. Cohort 3 is held out
  within the same study; it is not an independent external study.
- **GSE267097:** pretreatment peripheral-blood PBMC scRNA-seq, 57 treated
  patients. The 10x libraries used in the model-ready matrix are subject to a
  strict GEO sample-title gate: baseline/pre-treatment only. The broader paper
  also describes matched infusion-product material, but those samples must not
  be silently mixed into this pretreatment matrix.

## Candidate sources

| Source | Published design / size | Assay and endpoint | Current decision |
|---|---|---|---|
| [GSE290722](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE290722) | 32 LBCL patients in ZUMA-1; 92 longitudinal PBMC samples at leukapheresis, 4 weeks, 6 months and 12 months. | Processed single-cell RNA/TCR files; article reports one-month response and long-term response groups. | **Highest-priority external/temporal candidate**, but only leukapheresis/baseline samples may be used for a pretreatment predictor. Raw reads are controlled by a data-use agreement; processed GEO files are publicly deposited. Check overlap with other ZUMA-1-derived studies before calling it independent. |
| [GSE273170](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE273170) | 50 LBCL patients treated with axi-cel; serial PBMC samples at baseline, day 7/day 14, plus infusion-product samples. | CITE-seq/scRNA/scTCR and flow/CyTOF; baseline immune state and response are studied. | **Promising, access-dependent candidate.** GEO states raw data are available through dbGaP (phs002922.v2); inspect which processed supplementary tables are sufficient and obtain authorization for controlled raw data. Never pool baseline PBMC, infusion-product and post-infusion samples. Verify possible ZUMA-1 overlap with GSE290722. |
| [GSE248835](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE248835) | 256 pretreatment ZUMA-7 tumor biopsies: 134 axi-cel and 122 standard-of-care. | NanoString PanCancer IO360 / lymphoma panel; `Ongoing` = sustained response (58), `Others` = treatment failure (70), `Missing` = unclassified (6) within axi-cel. | **Crosswalk and assay-specific preprocessing passed.** Exact sample title ↔ matrix-column match 256/256; 256 unique derived patient keys; 128 labeled axi-cel patients retained, 122 SOC comparators and 6 unclassified axi-cel samples excluded. 817 features preserved as author-normalized values. Internal patient split: 89 train / 20 validation / 19 held-out test. Crosswalk SHA-256: `eb2d79aecb83b18cbd5f2387442eb9dc63939d8f40154bd0afac17aa867fd9e3`; normalized model matrix SHA-256: `3e68475904f8e8a9fcd69da094efdb2f6cc1f2a31ef2f09585ad7f703100d5f8`. **Not model-ready and not external validation**: one trial only, no model fitted, no independent center holdout, separate assay from the HLA/CAR/antigen model. |
| [GSE243973](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE243973) | 77 patient leukapheresis samples plus 8 healthy donor controls; source study enrolled 95 patients overall. | NanoString nCounter 780-gene CAR-T panel; published four-gene signature (MS4A4A, CD86, CD163, SIGLEC5) stratifies PFS risk. | **Separate endpoint/assay track only.** GEO's EXP/poor-EXP sample field represents the published signature grouping, not a clean independent clinical outcome label. Do not train a response model against that field using the same expression data. Obtain patient-level day-90 response/PFS labels from supplementary clinical metadata before fitting any outcome model. |
| [GSE243325](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE243325) | 58 r/r DLBCL patients treated with tandem CD19/CD20 CAR-T; 27 durable responses >24 months, 15 no objective response and 11 relapses within 1 year. | Bulk RNA-seq and a small scRNA-seq subset (3 durable responders and 3 resistant patients); CAR-T product and pre-manufacture T-cell samples. | **Orthogonal biology only at present.** Different tandem CAR construct and different durable-response endpoint. GEO exposes 12 samples and a ~741 MB 10x archive, not a 58-patient scRNA cohort. Do not treat all 58 patients as if paired single-cell expression were deposited. |
| [ImmunoCAR Atlas](https://car-t-atlas.igib.res.in/) | Curated multi-study resource; site currently reports 43 datasets and ~5.7 million cells, with patient, sample, therapy, tissue and timepoint metadata. | Harmonized single-cell atlas spanning multiple cancers, tissues and CAR-T modalities. | **High-value discovery/indexing source, not automatically an independent cohort.** It reuses public studies; deduplicate by underlying GEO accession and patient/sample IDs before external validation. Filter to the same disease, therapy, tissue and baseline timepoint. |


## Controlled-access multicenter real-world candidate

**UC Health / UCSF multicenter axi-cel cohort (416 patients, six academic health centers).** A 2025 *Blood Advances* study reports 416 adults with DLBCL treated with axi-cel across six UC academic health centers. The early-relapse model used 387 patients with at least six months of follow-up and reported an out-of-sample AUROC of 0.82 (95% CI 0.72–0.97). Leading model variables include age and laboratory tests measured within 24 hours after infusion. The study also reports severe CRS and ICANS-like toxicity outcomes; its ICANS ascertainment is a structured-data proxy and does not fully implement all ASTCT neurological assessment elements.

- Publication: https://ashpublications.org/bloodadvances/article/doi/10.1182/bloodadvances.2025016375/547095
- Data are derived from the UC Health Data Warehouse and are **not a public patient-level download**. Access requires an investigator/institutional collaboration or a formal data request.
- Intended relevance: a possible independent multicenter benchmark for post-infusion relapse-risk and safety modules, not a direct validation set for a pretreatment CAR-design model. Features measured after infusion must never be used to claim pretreatment prediction.
- Deduplication is required: the publication notes that some UCLA patients may have appeared in an earlier real-world study.
- Before reuse, obtain data custodian approval, governance/ethics determination, data dictionary, outcome definitions, site identifiers, overlap audit and a frozen validation plan.

This is a realistic candidate path for multicenter evidence, but **it is not currently available to CellForge** and does not close the gate.

## Rules for accepting a new cohort

1. **One row per patient for supervised prediction.** Repeated samples and cells
   from the same patient must remain within one partition.
2. **Pretreatment feature eligibility.** Only leukapheresis/baseline samples can
   enter a model intended to predict response before infusion. Infusion product,
   day-7/day-14, four-week and later samples belong to separate tasks.
3. **Endpoint compatibility.** R/NR at one month, day-90 objective response,
   durable response beyond 24 months and PFS are different endpoints. Keep them
   separate unless a prespecified harmonization protocol is defensible.
4. **Assay compatibility.** cfRNA, bulk RNA, NanoString, scRNA-seq and TCR
   repertoires are distinct feature spaces. They must not be column-concatenated
   or treated as identical measures.
5. **Overlap and provenance.** Match study, trial, patient pseudonym, sample
   alias, product and site. A second GEO accession is not proof of an
   independent cohort.
6. **No label inference.** Signature classes or sample names must not be
   substituted for patient-level clinical outcomes.
7. **Governance.** Check repository-specific terms, consent, data-use agreements
   and redistribution restrictions before committing any source or derived
   patient-level data.

## Next experiment gate

The immediate best candidate is a patient-level, baseline-only analysis of
GSE290722, contingent on a documented cross-study overlap audit with GSE273170
and the existing GSE267097 cohort. If the overlap cannot be ruled out, use it as
a longitudinal biological replication set, not as independent external
validation. GSE243973 should be developed as a separate PFS-risk track only
after actual clinical endpoint labels are obtained. The current CellForge
response baselines remain **NO-GO for production** until larger independent
cohorts demonstrate calibration, discrimination, subgroup reliability and
clinical utility.

## Source notes

- GSE290722's study reports 32 ZUMA-1 LBCL patients and longitudinal PBMC
  sampling at leukapheresis, four weeks, six months and twelve months. The GEO
  BioProject notes processed data are public while raw reads require a data-use
  agreement.
- GSE273170's GEO record describes 50 axi-cel patients, baseline/day-7/day-14
  PBMCs and infusion products; the submitter states raw data are available
  through dbGaP.
- GSE243973's GEO record describes 77 patient leukapheresis transcriptomes and
  8 donor controls; its publication defines the EXP/poor-EXP grouping through
  the four-gene signature and reports its relation to short PFS.
- GSE243325's GEO record describes the 58-patient tandemCAR cohort, but lists
  12 GEO samples and a six-patient single-cell subset.
- ImmunoCAR Atlas help describes dataset, patient, sample, tissue and timepoint
  metadata and download options. Its component datasets need accession-level
  deduplication.

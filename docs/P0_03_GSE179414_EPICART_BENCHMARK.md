# P0-03 — GSE179414 / EPICART: target-specific CD19 CAR-T research benchmark

Assessment date: 2026-12-18
Status: **PUBLIC PROCESSED DATASET IDENTIFIED; NOT INGESTED OR REPRODUCED; RESEARCH-ONLY CANDIDATE**

## Why this dataset matters

The EPICART study reports 114 patients with B-cell malignancies receiving CD19 CAR-T across three clinical trials. The authors split the cohort into a discovery set of 79 and a validation set of 35. The reported validation-set performance for complete response (CR) was:
- Accuracy: 82.9% (95% CI 66.4%–93.4%)
- Sensitivity: 87.5%
- Specificity: 72.7%
- ROC-AUC: 0.80

The model is based on 18 DNA-methylation CpG loci measured in preinfusion CD19 CAR-transduced T cells (EPICART signature), not on tumor antigen expression or HLA genotype. The reported discovery cross-validation AUC was 0.83 (95% CI 0.75–0.91).

## GEO source and privacy boundary

- Accession: GSE179414
- GEO page: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE179414
- Platform: Infinium MethylationEPIC.
- GEO advertises 157 sample records and processed methylation matrices.
- Public supplementary files include processed methylation matrices; the processed transduced-cell matrix is listed at 452.2 MB.
- The submitter explicitly states that raw IDAT files are withheld because SNP information in those files could be used to identify patients.
- GEO sample metadata includes patient identifier codes, transduction status, age, sex and disease. Do not publish patient-level data or attempt re-identification.

## Endpoints and validation

The paper defines clinical response as CR versus non-CR and also studies event-free survival (EFS) and overall survival (OS). The 79/35 cohort split includes three academic clinical trials. This is a useful published held-out validation benchmark, but not a fresh CellForge-run, third-party external validation.

CRS and ICANS were analyzed as grade 0 versus grades 1–5. However, the methylation features initially associated with CRS/ICANS did not survive the paper's FDR correction. Consequently, this study does **not** close the CellForge CRS/ICANS predictive-validation gate. It also does not contain ICAHT validation evidence.

The supplementary archive is listed by the article as a 2.9 MB ZIP, but direct download through the tested PMC/OUP paths was blocked (CAPTCHA/HTTP 403) in this assessment. The full GEO family SOFT record is 440,483,401 bytes; only a bounded 8 MiB probe was made, so no complete SOFT file was saved or parsed. No processed matrix or raw methylation payload was downloaded in this assessment.

## Compatibility with CellForge v2

| v2 requirement | GSE179414 status |
|---|---|
| Quantitative HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1, CEA tumor antigen panel | Not present |
| Patient HLA genotype/dosage | Not present in the public sample characteristics; raw IDAT withheld for privacy |
| Actual CAR product / construct | Cohort is CD19-directed CAR-T; product/construct-specific linkage must be confirmed from permitted clinical metadata |
| Preinfusion product molecular features | Yes — DNA methylation of transduced CAR-T cells |
| CR/non-CR endpoint | Reported in article; patient-row label mapping not ingested in this assessment |
| CRS / ICANS grades | Reported in aggregate and analyzed in the study; patient-row mapping not ingested |
| Independent validation split | Published 35-patient validation set; not reproduced by CellForge |
| Commercial-use rights | Article is CC BY-NC; GEO data reuse/licensing and any commercial permission need explicit review before product integration |

## Recommended treatment in CellForge

1. Keep this as a separate `CD19_CART_PRODUCT_EPIGENETIC` benchmark/model track, not as v2 training data.
2. Obtain the permitted patient-level endpoint-to-GEO-sample mapping from the authors or supplement, and obtain written permission for any commercial use.
3. Reproduce the locked 18-CpG predictor on the published split only after labels, sample mappings, feature preprocessing and permitted-use terms are verified.
4. Report CR prediction separately from CRS/ICANS. Do not claim toxicity prediction from the published aggregate outcomes.
5. Keep the legacy eight-antigen/HLA model blocked until a compatible, authorized, patient-level cohort exists.

## References

- Garcia-Prieto et al. JNCI 2022, DOI: https://doi.org/10.1093/jnci/djab194
- GEO GSE179414: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE179414
- Full article: https://pmc.ncbi.nlm.nih.gov/articles/PMC8902331/

**Decision:** GSE179414 materially strengthens the evidence base for a separate, target-specific CD19 CAR-T product epigenetic research track. It does not validate CellForge v2, does not independently validate CRS/ICANS/ICAHT, and does not establish TRL 5 for CellForge.

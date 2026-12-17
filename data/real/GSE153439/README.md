# GSE153439 Moffitt paired-assay audit

This folder records a source-level specimen crosswalk between two GEO assay subseries from the same Moffitt Cancer Center study:

- [GSE153437](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE153437): 25 pretreatment tumor-biopsy bulk RNA-seq samples.
- [GSE153438](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE153438): 36 pretreatment tumor-biopsy NanoString IO360 samples.
- Both are subseries of [GSE153439](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE153439).

## Verified sample-level crosswalk

The sample-title EXP tokens were compared across the GEO GSM records. Fifteen specimen experiment IDs occur in both assay subseries. The exact GSM mapping and source labels are in `moffitt_assay_crosswalk.csv`.

- Shared specimen experiment IDs: 15.
- Durable-response labels agree: 15/15.
- Neurotoxicity labels agree: 14/15.
- Discordant neurotoxicity label: `EXP964RNA13` — GSE153437 reports `High` for grade 3–4 severe neurotoxicity, while GSE153438 reports `Low`.

The discordant pair must be excluded from paired neurotoxicity analyses until the source discrepancy is adjudicated. Do not infer which source label is correct.

## Interpretation and permitted use

These are two assay subseries from one Moffitt study, not two independent cohorts. The EXP-token crosswalk is specimen-level evidence; it is not direct patient-identity verification. The paired assays can support exploratory cross-platform consistency checks after expression matrices are ingested and gene identifiers are harmonized.

The cohort is independent-center relative to the Dana-Farber GSE325315 cfRNA cohort, but both Moffitt datasets are pretreatment tumor tissue, not plasma cfRNA. They therefore cannot directly validate the GSE325315 cfRNA classifier. Do not pool RNA-seq and NanoString expression matrices. Preserve DR, NDR and Insufficient Followup as distinct source labels. Keep neurotoxicity separate from CRS and do not automatically relabel the GEO endpoint as ASTCT ICANS.

No predictive model is trained or promoted by this audit. This file contains public GEO sample metadata only and no direct identifiers.

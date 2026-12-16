# CellForge combined cohort staging

This folder is a cohort registry and feature-compatibility map, not a pooled patient table.

## Selected sources and their distinct roles

- **GSE290722 (real, 32 enrolled; 29 with published outcomes):** 32 retained baseline processed PBMC single-cell RNA matrices, 156,548 baseline cell IDs and 405,775 per-cell author metadata rows. The mapped outcome groups are 13 long-term responders (LtR), 8 relapsed (R), 8 non-responders (NR) and 3 Unknown. `R` means **Relapsed**, not responder. Baseline cell-to-GSM/patient mapping passed; cross-study overlap and feature harmonisation remain pending.
- **GSE325315 (real, n=91):** pretreatment plasma cfRNA count matrix and response labels; research-only Cohort-3 holdout.
- **JCI207142-WRS (real, n=41):** post-infusion plasma WRS/IL-6 and source CRS/ICANS grades; highest overlap with the early toxicity-monitoring pathway. No publisher patient-ID crosswalk is supplied.
- **CELLFORGE-SYNTHETIC-CAR-T-300 (synthetic, n=300):** HLA, tumor-antigen, CAR type and simulated response/design fields; engineering fixtures only.

No row-level join is permitted between these sources. They differ in patients, assays, timepoints and endpoint definitions; no shared patient-identity crosswalk exists. The feature_map.csv documents compatible and incompatible fields.

## Critical boundaries

- Do not pool real and synthetic rows for model evaluation or present generated values as patient observations.
- Do not pool PBMC single-cell expression, plasma cfRNA counts and plasma protein ELISA into one feature matrix without a pre-specified assay-harmonisation protocol.
- The GSE290722 artifact retains only processed baseline single-cell RNA matrices and author metadata; TCR sample records are present in GEO annotations, but TCR expression/clonotype matrices and controlled raw FASTQ are not downloaded.
- The GSE290722 29 published response outcomes match the published count groups; 3 mapped participant aliases are Unknown. R means Relapsed.
- Synthetic Neurological_Toxicity is a binary engineering field, not an ICANS grade.
- JCI WRS/IL-6 numeric units are not explicit in the workbook cells; values are preserved as reported without conversion.
- No real HLA genotype or tumor-antigen expression data are staged in the selected sources; those fields remain synthetic-only.
- All outputs remain research-only with clinical_use=false.

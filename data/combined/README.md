# CellForge combined cohort staging

This folder is a cohort registry and feature-compatibility map, not a pooled patient table.

## Selected sources

- JCI207142-WRS (real, n=41): post-infusion plasma WRS/IL-6 and source CRS/ICANS grades. Highest overlap with the product's early toxicity-monitoring pathway. The workbook does not supply publisher patient IDs or a row-level crosswalk; CellForge row keys are technical indices only.
- GSE325315 (real, n=91): pretreatment plasma cfRNA and response labels; best existing overlap with the response research pathway.
- CELLFORGE-SYNTHETIC-CAR-T-300 (synthetic, n=300): HLA, tumor-antigen expression, CAR type and simulated response/design fields; engineering fixtures only.

No row-level join is permitted between these sources. They do not share an identity crosswalk and represent different assays, timepoints and endpoints. The feature_map.csv specifies compatible and incompatible fields.

## Critical boundaries

- Do not pool real and synthetic rows for model evaluation or present generated values as patient observations.
- Synthetic Neurological_Toxicity is a binary engineering field, not an ICANS grade.
- JCI WRS/IL-6 numeric units are not explicit in the downloaded support workbook; values are preserved as reported without conversion.
- JCI is post-infusion toxicity monitoring, not a pretreatment response predictor.
- All outputs remain clinical_use=false.

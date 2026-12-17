# Real-data substitution decision and synthetic-feature replacement matrix

**Status:** research-only dataset routing decision; no clinical deployment or production-model promotion.
**Reviewed:** 2026-12-17
**Branch:** `data/real-cohort-ingestion`

## Decision

The highest direct overlap with the synthetic response endpoint is **GSE267097**: it has a patient-level CAR-T response label and pretreatment peripheral-blood immune-composition features. It replaces the synthetic response labels/features only in the dedicated PBMC response research track. It does **not** replace the synthetic HLA, tumor-antigen-expression, or CAR-design columns because the real cohort does not contain those patient-linked fields.

The second response cohort is **GSE325315**, pretreatment plasma cfRNA with 91 patients and response labels. It is the strongest modality-specific alternative for the cfRNA research module, but it is a separate assay track, not a row-wise replacement for PBMC composition. Its same-institution Cohort-3 holdout AUC is 0.616 (95% patient-bootstrap CI 0.404–0.808), balanced accuracy 0.52, sensitivity 0.84 and specificity 0.20; the candidate is weak/non-promotable.

**GSE290722** contributes baseline PBMC single-cell data with outcome groups LtR/R/NR/Unknown. Crucial semantic safeguard: in this source, **R means relapsed**, not responder. It may support separate cell-state/composition research but cannot be merged with GSE267097 response labels without harmonized endpoint definitions.

For toxicity modules, **JCI207142-WRS** contributes real post-infusion plasma WRS/IL-6 and source CRS/ICANS grades (41 anonymous ordered rows; no publisher patient crosswalk). It replaces synthetic WRS/IL-6/clinical-grade demo values only inside that toxicity monitoring track. It is not a pre-infusion response cohort, and anonymous row order must not be joined to patient profiles. **GSE200296** provides a separate NanoString CRS cohort (43 samples, reported 40 CRS/3 no-CRS); strong class imbalance means it is not a balanced independent validation.

## Feature-by-feature replacement

| Synthetic field/module | Real source with closest overlap | Replacement decision |
|---|---|---|
| `Treatment_Response` / R-NR response label | GSE267097 (response_1m_or_3m; 52 after source notebook exclusions) | Replace only in the PBMC response research dataset; preserve endpoint and source cohort identity. |
| PBMC composition/ratios | GSE267097; GSE290722 as a distinct source | Replace synthetic composition values in a PBMC feature research module only. |
| Plasma cfRNA expression | GSE325315 | Use as a distinct cfRNA module; not a substitute for PBMC features. |
| CRS grades | JCI207142-WRS; GSE200296 separately | Replace synthetic CRS values within cohort-specific toxicity research only; do not combine or harmonize without prespecified protocol. |
| ICANS grade / neurological toxicity | JCI207142-WRS only among staged sources | Source grade may be used in its own research track. Synthetic binary neurological flag is **not** an ICANS grade and must not be mapped to it. |
| WRS / IL-6 | JCI207142-WRS | Use source measures in toxicity monitoring module; retain timing and units as reported, with units flagged where unknown. |
| HLA genotype | None patient-linked in the staged cohorts | No replacement available. Keep synthetic HLA only as an engineering fixture, not as real-patient data. |
| Tumor antigen expression | None patient-linked in the staged cohorts | No replacement available. Keep synthetic antigen-expression only as an engineering fixture. |
| CAR product/target per patient | Cohort-level context only in these sources | No patient-level replacement without verified crosswalk. |
| Longitudinal synthetic response days | No directly matched harmonized longitudinal dataset staged | No replacement; retain only as synthetic simulation/testing output. |

## Guardrails and validation

- Updated `data/combined/feature_map.csv` with the GSE267097 and GSE200296 sources and explicit feature compatibility, endpoint, and identity restrictions.
- Never combine rows from distinct cohorts or real and synthetic records by row order or generated identifiers.
- Do not feed real PBMC or cfRNA cohort records into the legacy simulation feature builder (HLA + antigen expression + CAR efficacy). That model's feature schema is incompatible with these real cohorts.
- Existing legacy model registry remains a synthetic/demo candidate and production promotion remains disabled. The cohort-specific real-data baselines already tracked under `data/real/GSE267097/derived/` and `data/real/GSE325315/` remain research-only.
- Synthetic data remain available solely as software engineering/test fixtures for app flows that have no corresponding real data, rather than being represented as biological evidence.
- All outputs remain `clinical_use=false`.

## Sources in the repository

- `data/real/manifest.json`
- `data/combined/README.md`
- `data/combined/feature_map.csv`
- `data/real/GSE267097/derived/gse267097_research_baseline_report.json`
- `data/real/GSE325315/GSE325315_cfRNA_baseline_report.json`
- `data/real/GSE200296/GSE200296_qc_report.json`

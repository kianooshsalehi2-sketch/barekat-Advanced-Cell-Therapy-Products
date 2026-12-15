# CellForge real-data intake

This directory stores immutable source snapshots for provenance review. These files are **not yet approved for model training or clinical prediction**.

## Current intake

| Dataset | File records | Columns | Observed outcome values | Intake decision |
|---|---:|---:|---|---|
| GSE267097 | 58 | 29 | R=43, NR=15 | Raw archive only; reconcile file count and endpoint |
| Haradhvala / GSE197268 candidate export | 20 | 19 | R=10, NR=10 | Raw archive only; verify source derivation and response coding |

The values above describe the downloaded CSV files, not necessarily the complete clinical cohorts. See `manifest.json` for exact SHA-256 hashes, source URLs, and quality flags.

## Critical scientific constraints

1. Preserve original files unchanged under the dataset-specific folders.
2. Do not mix the two cohorts into one training table.
3. Do not treat the Haradhvala `R` label as equivalent to responder without reconciling the source study's three outcome groups (LtR, R=relapsed, NR).
4. Do not assume the GSE267097 field `response_1m_or_3m` defines a uniform endpoint until it is reconciled with the publication supplement and GEO records.
5. Keep subject identifiers as grouping keys. Any train/test split must be subject-level, never row- or cell-level.
6. Do not map the existing synthetic CAR_Type, HLA, or antigen-expression features onto these real feature tables. Their schemas describe different measurements.
7. Do not delete the synthetic generator yet: it remains a demo/test fixture, but it must not be used as evidence of biological validity.

## Next validation gates

- Reconcile GSE267097's 58 file records against the publication's 57-patient cohort and its supplementary tables.
- Trace the 20-row Haradhvala-derived export to its upstream analysis and identify the Product encoding and outcome derivation.
- Build a versioned harmonization specification only after units, endpoints, timepoints, treatment products, and patient identifiers are understood.
- Create a separate real-data training pipeline using patient-grouped validation after those gates pass.
- Perform external validation only on a cohort that was not used for feature selection, tuning, or model fitting.

## Provenance

Acquisition date: 2026-12-15. Source snapshots were fetched from the URLs recorded in `manifest.json`. SHA-256 values are computed over the exact stored UTF-8 bytes.

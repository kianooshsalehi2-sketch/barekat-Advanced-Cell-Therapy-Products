# GSE248835 — pretreatment tumor NanoString cohort

This is the highest-overlap currently public cohort identified for an orthogonal pretreatment tumor-transcriptomic CAR-T research track.

- GEO accession: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE248835
- Platform: GPL33963, NanoString Human PanCancer IO360 and Lymphoma Subtyping Test
- Cohort: 256 pretreatment tumor biopsies from ZUMA-7; 134 axi-cel and 122 standard-of-care samples
- Published sample metadata: event-free survival time/event, duration-of-response time/event, grade 3+ CRS and grade 3+ neurotoxicity
- Matrix: 817 normalized linear-count features
- Download and audit: python scripts/ingest_gse248835_tumor_nano.py --data-dir data/real/GSE248835 --out-dir gse248835-evidence

The intake script downloads the GEO Series Matrix (`GSE248835_series_matrix.txt.gz`) and GPL33963 platform annotation, stores the source bytes under raw/, and creates normalized expression, sample metadata and platform annotation under processed/, together with SHA-256 provenance. The Series Matrix is NCBI's analysis-ready format for a GSE: sample metadata is followed by one expression matrix with features as rows and samples as columns.

## Compatibility boundary

These measurements are RNA expression, not direct surface-protein percentages from flow cytometry, and do not provide HLA genotype/dosage. CD19 transcript measurements must not be relabelled as CD19 surface-protein density. This cohort is a separate research_only transcriptomic track; it is not used to fit, retrain or validate the current v2 predictor.

For CAR-T-specific outcome analyses, use the axi-cel arm only. Do not mix the standard-of-care arm into a CAR-T response pool. Preserve event-free survival as time-to-event data rather than forcing it into a binary response label.

## Redistribution

GEO lists the platform distribution as custom-commercial. Source files are fetched at runtime and are not committed to Git until applicable redistribution and platform-use terms are reviewed. The repository stores the accession metadata, code, provenance policy and tests; local executions keep downloaded files in the accession-organized directory.

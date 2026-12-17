# GSE200296 — NanoString CRS cohort intake

**Source:** NCBI GEO GSE200296  
**Assay:** CD22 CAR-T infusion-product NanoString gene-expression profiling  
**Published cohort:** 43 samples; 40 CRS and 3 no-CRS in the source publication  
**Use restriction:** Exploratory research only. This cohort is not a stand-alone CRS occurrence prediction or clinical validation set because the no-CRS class contains only three samples.

## Acquisition

Run from the repository root:

\`\`\`bash
make fetch-gse200296
make qc-gse200296
\`\`\`

The allow-listed intake downloads the official NCBI GEO GSE200296_RAW.tar and GSE200296_series_matrix.txt.gz files. It extracts only the expected per-sample GSM*.RCC.gz entries using path-safe tar handling, validates gzip CRCs, and requires exact equality between RCC GSM accessions and Series Matrix sample identifiers.

## Output files

| Output | Purpose |
|---|---|
| GSE200296_RAW.tar | Original GEO RCC archive |
| GSE200296_series_matrix.txt.gz | Original GEO sample annotations source |
| rcc/*.RCC.gz | Original per-sample NanoString RCC files |
| GSE200296_counts_matrix.csv.gz | Unnormalized probe-by-sample matrix; CodeClass, Name, Accession and one column per GEO GSM |
| GSE200296_sample_metadata.csv | GEO sample annotations, preserving repeated characteristics as separate fields |
| GSE200296_rcc_attributes.csv | Instrument/RCC attributes and the original RCC Sample ID |
| download_metadata.json | Byte sizes, SHA-256, accession reconciliation, probe-panel checks and use restrictions |
| GSE200296_qc_report.json | Descriptive counts and input-hash QC report; not a normalization or model report |
| GSE200296_qc_per_sample.csv | Per-sample raw totals, code-class totals and joined instrument attributes |

## Data handling rules

- Raw counts are integer counts, not normalized values.
- Probe identity is the tuple (CodeClass, Name, Accession).
- An empty Accession is retained for control probes when CodeClass and Name are present.
- The parser rejects duplicate probe keys, negative or non-integer counts, inconsistent probe panels and sample-ID mismatches.
- GEO CRS-related annotations remain raw strings. Binary labels and grades are not inferred.
- Run `make qc-gse200296` to produce descriptive raw-count and instrument-attribute summaries; the QC command has no clinical thresholds and does not compare outcome groups.
- The intake and QC commands perform no normalization, model training, calibration, external validation or clinical inference.
- Never combine GSE200296 with GSE267097 as if their modalities or endpoints were interchangeable.
- The 40:3 published class balance is too imbalanced for a reliable stand-alone occurrence predictor. Use it for descriptive and exploratory product-expression analysis only.

## Current implementation state

The downloader, parser, provenance report and tests are committed on the feature branch. Binary cohort files are not considered staged until the intake command successfully runs and the generated report, hashes and source assets are committed. GitHub Actions execution must be verified before treating the acquisition as complete.

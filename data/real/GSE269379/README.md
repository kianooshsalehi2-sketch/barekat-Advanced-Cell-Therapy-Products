# GSE269379 — ICANS metadata-only intake

**Role:** Mechanistic ICANS research cohort metadata.  
**Use restriction:** Not suitable for ICANS event prediction or clinical validation.

Acquire the small public GEO metadata and pool sample-ID files with:

```bash
make fetch-gse269379-metadata
```

The intake preserves the original compressed source files, creates lossless CSV extracts, and writes metadata_intake_report.json with source/extract SHA-256 values, sizes, headers and row counts.

The pipeline deliberately does not download the approximately 211 MB single-cell/TCR archive, infer patient-level case/control labels, or train an ICANS model. The cohort is case-enriched, and the existing public comparator samples do not establish an adequate CAR-T-treated no-ICANS control group.

After ingestion, run:

```bash
make validate-toxicity-metadata
```

This checks source hashes, extract hashes, candidate-registry references and metadata-only safeguards. It does not validate clinical endpoints.

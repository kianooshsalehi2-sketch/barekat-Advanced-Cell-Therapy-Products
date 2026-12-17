# GSE216005 — ICAHT metadata-only intake

**Role:** Mechanistic research metadata for prolonged cytopenia following CD19 CAR-T.  
**Use restriction:** No ICAHT prediction or clinical validation claim.

Acquire only the public GEO Series Matrix with:

```bash
make fetch-gse216005-metadata
```

The intake preserves the original compressed Series Matrix, exports the sample annotations to CSV while retaining repeated characteristics as separate columns, and writes metadata_intake_report.json with source/extract hashes, sample IDs and annotation fields.

The approximately 807 MB supplementary archive and privacy-restricted EGA raw data are not downloaded. Sample metadata alone does not provide a reconciled patient-level endpoint table. Cytopenia grade, onset time, duration beyond day 30, treatment product, attribution and repeated-sample-to-patient mapping remain pending review.

After ingestion, run:

```bash
make validate-toxicity-metadata
```

This checks source hashes, extract hashes, the expected 22 GEO sample records, candidate-registry references and metadata-only safeguards. It does not validate clinical endpoints or support model training.

# Real-data reconciliation and QC — 2026-12-17

**Implementation status:** Download, integrity checks, source-level mapping, archive inventory reconciliation, and QC all passed in GitHub Actions run [50088974932](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50088974932). The final workflow artifact completed successfully: 2,478,181,303 bytes; artifact SHA-256 `575fbcb707c46ff50f766b371db514985480312cead7e2bf67ac4e9f188e3ffb`; retained until 2026-12-31 15:33 UTC. The artifact includes the downloaded GSE267097 10x TAR, source files, processed tables, SHA-256 inventory, crosswalk CSVs and reconciliation/QC reports. The data are retained as an Actions artifact, not committed to the public repository.

## GSE325315 — pretreatment plasma cfRNA

Source: [NCBI GEO GSE325315](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315)  
Publication: [Cell-free RNA signatures and CAR-T outcomes](https://pmc.ncbi.nlm.nih.gov/articles/PMC13015665/)

- Author-provided public count matrix downloaded and gzip integrity verified.
- Matrix dimensions: 60,708 feature rows × 91 sample columns (plus the feature identifier column).
- GEO SOFT sample manifest: 91 sample records.
- Matrix-column ↔ GEO subject ID ↔ GSM accession ↔ response label: **91/91 matched**.
- Patient-level response labels: 64 responders (R), 27 non-responders (NR).
- Cohort split: Cohort 1 = 28 (17 R / 11 NR); Cohort 2 = 28 (22 R / 6 NR); Cohort 3 = 35 (25 R / 10 NR).
- No unmatched sample columns, extra subject IDs, duplicate sample columns, or invalid R/NR labels were found.
- The publication describes Cohorts 1+2 as discovery and Cohort 3 as a separate validation cohort within the study. Preserve this source split; do not randomly mix its cohorts.

**Data-type caveat:** GEO explicitly states that raw sequencing reads are not shared because of patient privacy concerns. The available CSV is an author-provided count matrix; it must not be described as raw FASTQ.

Selected source-file SHA-256 values from the successful intake:
| File | Bytes | SHA-256 |
|---|---:|---|
| GSE325315_counts_raw_cart_paper.csv.gz | 2,796,795 | 48ff29898dc06e391c5c0e9f97d230b032032b063e6822362ec0b9f293de2eb0 |
| GSE325315_series_matrix.txt.gz | 6,789 | 0dac0570da5107ca637068d4cfb4e56dbf65bf4c4016003fca8c207b85c0c02f |
| GSE325315_family.soft.gz | 7,877 | ebff2c906b99c3af51bb0e91f0ea8b431473cfc71c5e8f6bb25f0ae6b3f136d6 |

## GSE267097 — single-cell immune context and CAR-T product

Source: [NCBI GEO GSE267097](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE267097)  
Original analysis code: [AmitLab/CAR_T](https://github.com/AmitLab/CAR_T)  
Publication DOI: 10.1158/0008-5472.CAN-25-3596

- Annotated GEO metadata downloaded and gzip integrity verified.
- Annotated cell rows: 107,803 total; 91,246 patient-cell rows and 16,557 healthy-control rows.
- 57 treated patients identified after separating healthy controls.
- Patient-level response labels from the published metadata field `response_1m_or_3m`: 42 responders (R), 15 non-responders (NR).
- Product-level patient counts: NOV 24, GIL 23, POC 10.
- All cells belonging to each treated patient had a consistent response label, product and CAR-type assignment in the source metadata.
- Cell rows are not independent patients. All downstream splits and metrics must be performed at patient level.
- The separate `response_3m` field includes `???` entries; it was not silently substituted for the primary source field.

The full GEO 10x archive (`GSE267097_RAW.tar`, 2,463,569,920 bytes as listed in the GEO file inventory) was downloaded in the latest run. The intake step and reconciliation step both completed successfully. The reconciliation script hashes the TAR and checks its member names against the GEO `filelist.txt`; the reconciliation step passed, and the archive digest is in `reconciliation_report.json` in the workflow artifact.

Selected source-file SHA-256 values from the metadata-only successful intake:
| File | Bytes | SHA-256 |
|---|---:|---|
| GSE267097_GEO_metadata.tsv.gz | 4,532,048 | 9285c4431dd44fe20488a59d06c2ccc37c5d9d1ad6141a3b47a0029c56b0bd72 |
| GSE267097_series_matrix.txt.gz | 6,225 | f92a86423a0d16186b3cbdc4dd3a0db9be7181ae6b69f708d3ae952c8c86ec65 |
| GSE267097_family.soft.gz | 7,001 | 2a69e77774e1e74cbe6898e0f38fe705801723a558b8f91234da6fa4bbdc3b90 |
| filelist.txt | 5,751 | bbc3b2d3fc5a46efb066f9831cebe3a3652792342ff6c5f90b3fe044968eb31e |

## QC summary

### GSE325315 count matrix
- 60,708 rows and 91 sample columns.
- 0 blank rows, 0 exact duplicate rows, 0 ragged rows.
- 0 missing cells and 0 negative numeric values in the source matrix.
- 5,524,428 numeric cells checked.

### GSE267097 annotated metadata
- 107,803 cell-level records and 30 columns.
- 0 exact duplicate rows and 0 ragged rows.
- Missing values are retained and reported, not imputed. Examples: `B_presence` missing in 17,773 rows (16.49%); `Time_since_last_treatment_minus_apheresis_in_days` missing in 37,584 rows (34.86%).
- `response_3m` has 8,595 `???` values and remains a separate unresolved field.

### GEO 10x file inventory
- Corrected parser reads the GEO tab-separated `filelist.txt` format.
- 76 listed files across 28 GSM accessions.
- 16 matrix files, 16 barcode files, 16 feature files, 16 cell-to-patient mapping files, and 12 feature-reference files.
- Latest run additionally audits the downloaded TAR against the source inventory.

## Reproducibility and storage

- Pipeline code: `scripts/real_data_intake/intake.py` and `scripts/real_data_intake/reconcile.py`.
- Workflow: `.github/workflows/real-data-intake.yml`.
- Patient crosswalk CSVs, source files, processed tables, SHA-256 values, and JSON/Markdown reports are stored in the GitHub Actions artifact, with 14-day retention. Patient-level expression data are not committed to this public repository.
- The current intake report is a data-quality and provenance gate; it does not itself approve model training or prove clinical/biological validity.
- Keep the cfRNA and single-cell assays separate. Do not concatenate their expression matrices into one feature table.
- Before any model training, use a frozen patient-level split plan, confirm endpoint definitions and reuse terms, and perform assay-specific preprocessing and independent validation.

## Workflow evidence

- Latest full intake + reconciliation run and artifact: [Run 50088974932](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50088974932) · [Download artifact](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50088974932/artifacts/17132378391).
- Earlier completed download/QC run: [Run 50088937245](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50088937245).

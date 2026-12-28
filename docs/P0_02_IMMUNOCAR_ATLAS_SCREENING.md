# Priority P0-02 — ImmunoCAR Atlas and Open CAR-T single-cell atlas screening

Assessment date: 2026-12-18
Branch: security/stage-9-hardening
Screening implementation: scripts/screen_immunocar_atlas.py v1.3.2
Scope: public study detail-page metadata and bounded H5AD obs metadata only. No full H5AD payload or expression matrix X was downloaded.

## Executive decision

- ImmunoCAR Atlas patient-linked clinical metadata: FOUND.
- ImmunoCAR Atlas legacy-v2 input contract: INCOMPLETE_ON_AVAILABLE_METADATA.
- Open CAR-T single-cell atlas patient-level fields in the directly inspected H5AD: NOT ESTABLISHED.
- Open CAR-T linked workflow: patient-level schema documented in source code, but the matching compressed H5AD patient rows were not directly read.
- CRS/ICANS metadata sufficiency: INSUFFICIENT_FIELDS_IN_SCREENED_METADATA for both sources.
- Neither source is certified as a validated clinical dataset for CellForge v2 from this screening.

This is a metadata-compatibility screen, not proof of clinical validity, consent/redistribution rights, or independent model performance. Field presence is not equivalent to non-missing values, standardized adjudication, prospective sample selection, or clinical validation.

## 1. Correct ImmunoCAR retrieval path

The previous inferred path ending in /download/csv was incorrect and returned HTTP 404. The DataTables CSV control is a browser-side csvHtml5 export button; it has no server-side CSV href. The Clinical Features table is already server-rendered inside each public study detail page.

The corrected downloader therefore:
1. Reads the catalogue to discover study detail-page slugs.
2. Sends a bounded GET to /dataset/{slug}.
3. Parses only the HTML table with id clinical-table (or a table with explicit patient and sample identifiers).
4. Treats the table rows as sample-level records, retaining the explicit Patient ID linkage.
5. Generates an optional patient summary only where a patient has exactly one distinct Sample ID and no rows missing that Sample ID.
6. Replaces source patient identifiers with synthetic SCREEN_PATIENT keys in the summary; keeps a field only when exactly one non-missing value remains across that patient's source rows.
7. Records requested/final URLs, HTTP status, content type, bytes, SHA-256, elapsed time, extracted row/column counts, and per-study outcome.

The parser does not call the undocumented POST route and does not rely on the invalid /download/csv path. The current implementation also has bounded per-page, per-file, and cumulative transfer limits.

## 2. ImmunoCAR Atlas results

Source: https://car-t-atlas.igib.res.in/

- Catalogue/detail candidates inspected: 43.
- Clinical Features detail pages extracted successfully: 32.
- Detail pages returning server-side HTTP 500: 11.
- Total successful HTML transfer: 3,088,808 bytes.
- Parsed public HTML/API/catalogue tables: 56.
- Sample-level Clinical Features rows: 798 across 32 studies.
- Sum of per-study distinct Patient ID counts: 485. This is a per-study sum, not a globally deduplicated person count.
- Patient-summary tables created: 15.
- Patient identifiers in those 15 aggregation inputs: 417.
- De-identified patient-summary rows retained: 338.
- Excluded from those 15 summaries due to more than one distinct Sample ID: 79.
- The 338 retained rows are study-scoped screen summaries, not 338 globally unique or independent patients.

### Patient-level aggregation coverage

| Study/detail page | Sample rows | Patient IDs in source table | Retained patient-summary rows |
|---|---:|---:|---:|
| GSE197268_Axi-cel | 57 | 19 | 3 |
| GSE197268_Tisa-cel | 45 | 13 | Not created: multi-sample ambiguity |
| GSE217245 | 27 | 14 | 5 |
| GSE162975 | 59 | 26 | 11 |
| GSE290722 | 92 | 32 | 1 |
| GSE210079 | 24 | 11 | 3 |
| Sweden_e_mat | 22 | 22 | 22 |
| GSE208052 | 9 | 9 | 9 |
| GSE151511 | 24 | 24 | 24 |
| GSE246490 | 13 | 13 | 13 |
| GSE241783 | 59 | 59 | 59 |
| GSE255850 | 62 | 62 | 62 |
| GSE216005 | 22 | 22 | 22 |
| GSE197215 | 13 | 13 | 13 |
| GSE168940 | 9 | 9 | 9 |
| GSE262072 | 82 | 82 | 82 |

The table shows only studies for which a patient summary was produced or which were reviewed as high-interest examples; it is not the complete inventory of all 32 extracted pages. For GSE197268_Tisa-cel, a direct laptop check returned HTTP 200 and extracted the server-rendered table: 45 rows, 38 columns and 13 Patient IDs. The downloaded page was 133,888 bytes with SHA-256 0d766555f0671c71afe9ff5a430c9c9eae6afb2aab118b13c6bf254089d35e1e.

The patient-summary rule is deliberately conservative but is not a protocol-prespecified clinical sample-selection policy. Patients with multiple distinct samples are not collapsed by choosing an arbitrary visit. The retained per-patient fields are populated only when consistent across the rows for that patient; no raw source patient IDs or raw patient-row values are written into the report.

### Unavailable ImmunoCAR detail pages

The following 11 candidate pages returned HTTP 500 during the screening run:

- GSE274187_Clinical-Trial
- GSE274187_Ide-cel
- CARPALL
- Melenhorst et al Nature
- Michael-rade_Cilta-cel
- Michael-rade_Ide-cel
- DRYAD
- GSE234261_Cilta-cel
- GSE234261_Ide-cel
- GSE267097_Axi-cel
- GSE267097_Tisa-cel

Both GSE267097 pages were retried directly from the user's laptop after the screening run; both continued to return HTTP 500 INTERNAL SERVER ERROR. This is an upstream Atlas page availability limitation. The content of those pages was not inferred, and their clinical metadata was not counted as extracted.

### Observed feature fields and compatibility

Observed across the retrieved ImmunoCAR tables:

- Patient/sample linkage: Patient ID and Sample ID, with timepoint fields.
- Product/construct descriptors: Therapy, CAR Construct and CAR Type; catalogue-level CAR-T Therapy and Target are separate from patient-level treatment fields.
- Response annotations: Broad Response, Granular Response and some fixed-window fields such as Response 30D, Response 3M, Response 6M and Response 12M.
- CRS/ICANS annotations in some studies: CRS Grade and ICANS.
- A generic Toxicity field also occurs, but it is kept separate and is not re-labelled as CRS or ICANS.

Not observed as direct, quantitative tumor-surface measurements:

- HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1 and CEA percentage-positive panel values.
- A complete surface-protein assay method and units contract.

Relapse Phenotype fields contain qualitative labels such as CD19-positive, CD19-negative, CD19 weak/patchy or BCMA-negative. Relapse Assessment may identify IHC context. These annotations are not an eight-antigen quantitative surface panel, are not calibrated antigen density, and do not provide percentage-positive units.

HLA fields: none observed in the screened ImmunoCAR clinical metadata. CAR target labels in the catalogue (for example Anti-CD19 or Anti-BCMA) are not patient-specific tumor antigen measurements.

Response timing: Broad ResponseTime (M) and Granular ResponseTime (M) represent elapsed response time in months. Version 1.3.2 no longer counts generic response-time-in-months fields as an explicit response assessment day/date. Only explicit response assessment date/day fields satisfy that criterion. The extracted metadata did not establish the required explicit assessment day/date field.

Therefore the ImmunoCAR metadata does not satisfy the legacy-v2 contract: the eight direct surface antigens and HLA genotypes are absent; legacy CARv1/v2/v3 mapping is not evidenced; and a protocol-prespecified patient/sample selection rule is not established.

## 3. CRS/ICANS field-level screening

ImmunoCAR includes CRS Grade and ICANS fields in some patient-linked tables. These columns are not uniformly present across studies, and no explicit CRS/ICANS onset or follow-up clock field was established in the retained metadata. Generic Toxicity values such as Yes/No are not accepted as CRS or ICANS evidence. The available field names do not establish an ASTCT grading standard/version, onset window, follow-up completeness, missingness mechanism, or clinical adjudication.

The toxicity field-level gate therefore remains INSUFFICIENT_FIELDS_IN_SCREENED_METADATA. It is not appropriate to claim a validated CRS/ICANS prediction pathway from these annotations alone.

## 4. Open CAR-T single-cell atlas — Zenodo record 22903018

Source: https://zenodo.org/records/22903018
DOI: 10.5281/zenodo.22903018
Access right: open
License returned by record API: CC-BY-4.0

No separate small standalone clinical metadata file was returned in the record inventory. The five listed data payloads are large H5AD files:

| File | Size (bytes) | Record checksum |
|---|---:|---|
| Atlas_integ_scArches_FINAL_V5.h5ad.gz | 2,730,041,601 | MD5 15963e8123ddaa954d1a83a2ad7a4e09 |
| Seurat_merged_With_Celltypist_V5.h5ad.gz | 5,268,438,008 | MD5 b6d883ea4f50f7ee98733da166714fea |
| Python_scVI_adata_big_V4_state4.h5ad.gz | 2,424,128,609 | MD5 820f733164800bc1b9d04b84780c71c3 |
| Python_scVI_adata_big_V4_state4_Normalized.h5ad.gz | 5,058,500,147 | MD5 7ce93d47e62206156751bda3dcf5663c |
| scVI_hub_adata.h5ad | 15,470,172,725 | MD5 0bf2ec99e8fa9be7f6e37be2d345399d |

### Bounded H5AD obs inspection

- File inspected: scVI_hub_adata.h5ad (15,470,172,725 bytes).
- HTTP Range requests: 13.
- Bytes transferred: 13,631,488 (13 MiB).
- Cell metadata rows represented: 414,619.
- obs fields inspected: 19.
- Patient identifier field in this file's obs: not found.
- Full H5AD downloaded: no.
- Expression matrix X read: no.

The selected obs fields include Product, Product_norm, orig_ident, timepoint, barcode and cell-annotation/QC fields. These are cell-level study/product/timepoint annotations; they are not patient-level clinical endpoints. The Infusion label is not a CRS/ICANS onset clock.

### Linked analysis workflow schema (not direct payload evidence)

The Zenodo record links to https://github.com/ML4BM-Lab/Functional-cart-atlas. The linked scripts document a patient identifier Norm_Patient_Name, CAR_Construct, ScFv, CRS_Grade_Range, ICANS_Grade_Range, Age_Range, Sex, disease labels, Product_norm and Max_Response. The ICANS script recognizes grade categories 0, 1-2 and 3-4; the patient analysis uses response categories CR and NR and recognizes CD28 and 4-1BB costimulation. The linked analysis also notes CRS missingness.

The linked workflow is schema/code evidence only. The patient-analysis script corresponds to Python_scVI_adata_big_V4_state4.h5ad.gz, a 2.4 GB gzip file. The matched compressed payload's patient rows were not directly read or verified. The separately inspected scVI_hub_adata.h5ad is a different file and must not be used as a substitute for the V4 patient-level payload. HLA genotype and a quantitative eight-antigen surface panel are not documented in the linked patient contract.

Zenodo therefore remains INCOMPLETE_ON_AVAILABLE_METADATA for CellForge v2, and the CRS/ICANS evidence remains insufficient for clinical use.

## 5. Final gate matrix

| Criterion | ImmunoCAR Atlas | Zenodo CAR-T atlas |
|---|---|---|
| Patient-linked clinical metadata | Found in 32 retrieved study detail pages | Not found in directly inspected scVI-Hub obs |
| Direct patient-level payload verified | 15 conservative, de-identified sample summaries produced | No; linked workflow schema only |
| Prespecified sample-selection rule | Not established | Not established |
| Eight direct quantitative tumor-surface antigens | Not observed | Not observed |
| HLA-A*02:01 and HLA-DRB1*01:01 genotype/dosage | Not observed | Not observed |
| CAR product/construct | Observed in some patient tables | Documented in linked workflow, not payload-verified |
| Explicit legacy CARv1/v2/v3 mapping | Not observed | Not observed |
| Clinical response field | Observed | Documented in linked workflow, not payload-verified |
| Explicit response assessment day/date | Not established | Not established |
| CRS and ICANS endpoint fields | Observed in some ImmunoCAR cohorts | Documented in linked workflow, not payload-verified |
| CRS/ICANS onset or follow-up timing | Not observed | Not established |
| Clinical validation sufficiency | No | No |

## 6. Reproducibility and evidence

- Screening script version: 1.3.2.
- Assessment timestamp: 2026-12-18T10:53:33Z.
- GitHub Actions screening run: 50279881188 (run 86), successful.
- Evidence artifact ID: 17219485965; archive SHA-256: 20e28da01e089c5dbf75176c7f55b49cbfb077cc01e156f2f5a183bf35c8c885.
- Candidate detail pages attempted: 43.
- ImmunoCAR clinical-features HTML pages parsed: 32.
- ImmunoCAR source-page transfer: 3,088,808 bytes.
- Machine-readable field inventory and source fingerprints: immunocar_atlas_screening.json in the GitHub Actions artifact for the successful ImmunoCAR Atlas metadata screening run.
- The artifact includes the generated full screening report and JSON evidence. No patient-level raw rows are written to the report.
- The screen is restricted to public metadata and bounded H5AD obs range reads. It does not retrieve the expression matrix or bulk raw sequencing files.

The result is a reproducible metadata screen only. It does not make the dataset compatible with CellForge v2, does not replace synthetic training data, and does not establish TRL-5 clinical validation.

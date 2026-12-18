# Priority P0-02 — ImmunoCAR Atlas and Open CAR-T single-cell atlas screening

**Assessment date:** 2026-12-18T09:48:42Z
**Branch:** `security/stage-9-hardening`
**Scope:** Public catalogues, small metadata endpoints, linked source-code schema, and bounded HTTP Range inspection of selected H5AD obs metadata only; no full H5AD or expression matrix retrieval.

## Decision

- ImmunoCAR Atlas v2 metadata result: **INCOMPLETE_ON_AVAILABLE_METADATA**.
- Open CAR-T single-cell atlas v2 metadata result: **INCOMPLETE_ON_AVAILABLE_METADATA**.
- CRS/ICANS field-level screening: ImmunoCAR **INSUFFICIENT_FIELDS_IN_SCREENED_METADATA**; Zenodo **INSUFFICIENT_FIELDS_IN_SCREENED_METADATA**.
- Standalone CRS/ICANS toxicity-pathway sufficiency: **NO**; the linked field schema is not direct patient-row evidence, CRS missingness is noted, and onset/follow-up timing and grading-standard details are not established.
- Clinical or biological validity is not inferred from the presence of metadata field names.

The decision above is calculated from tables actually retrieved during this screening run. A missing field means it was not present in the metadata tables screened; it does not prove that the underlying study never collected that variable.

## 1. Exact legacy-v2 inputs used as the comparison contract

| Input group | Required data | Screening rule |
|---|---|---|
| Tumor surface antigen | HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1, CEA | Direct protein/surface measurement, documented method and percentage-positive scale; transcript counts are not treated as surface protein. |
| HLA genotype | HLA-A*02:01, HLA-DRB1*01:01 | Allele/genotype or sequence-based dosage fields; HLA expression alone is not genotype. |
| CAR product | Product/construct, target(s), actual treatment | Product-level fields must be observed; legacy CARv1/v2/v3 mapping is separately checked. |
| Patient/timepoint | Patient-level identifier and explicit pretreatment/baseline specimen or visit | Generic timepoint labels (e.g. infusion-product or post-infusion) do not by themselves establish a pretreatment tumor specimen. |
| Response endpoint | Clinical response field/definition and assessment day/date | A response-category field without an assessment day/date does not satisfy the full legacy-v2 endpoint contract. |

## 2. Source-by-source observed metadata

### ImmunoCAR Atlas

- Landing page/API: https://car-t-atlas.igib.res.in/
- Access status: `landing_page_reachable`
- Parsed public HTML/API/download tables: 9
- Separately downloaded metadata files: 0
- Patient-level metadata found: `False`
- No downloadable patient/clinical metadata table was identified and parsed.

| Table | Rows | Patient fields | Row grain |
|---|---:|---|---|
| /browse/by_study: HTML table 1 | 43 | none | unknown; no explicit patient/sample identifier |
| /browse/by_therapy: HTML table 1 | 12 | none | unknown; no explicit patient/sample identifier |
| /browse/by_cancer: HTML table 1 | 8 | none | unknown; no explicit patient/sample identifier |
| /browse/by_tissue: HTML table 1 | 21 | none | unknown; no explicit patient/sample identifier |
| /browse/by_timepoint: HTML table 1 | 23 | none | unknown; no explicit patient/sample identifier |
| /search/advanced-search: HTML table 1 | 5 | none | unknown; no explicit patient/sample identifier |
| /download: HTML table 1 | 43 | none | unknown; no explicit patient/sample identifier |
| /download: HTML table 2 | 16 | none | unknown; no explicit patient/sample identifier |
| https://car-t-atlas.igib.res.in/api/visitor_map: visitor_map:markers | 88 | none | unknown; no explicit patient/sample identifier |

**Public download-catalogue entries (catalogue metadata only)**

| Catalogue table | Dataset / integration | Approx. size | MD5 / checksum ID |
|---|---|---:|---|
| /download: HTML table 1 | CARPALL | 1.63 | 4266bd1ac272cc0ed8c7ca467810b787 |
| /download: HTML table 1 | DRYAD | 2.4 | d5a36a1b1058c112b951a31e0ae2108c |
| /download: HTML table 1 | GSE125881 | 3.52 | 9c533886deb999cf8674ab49493050d2 |
| /download: HTML table 1 | GSE143317 | 0.08 | 3fac29c82cd59df1a38eaea336175d31 |
| /download: HTML table 1 | GSE151310 | 0.38 | a06e69b01a18489591ff109ee9f97ba8 |
| /download: HTML table 1 | GSE151511 | 1.53 | 159c8f5d264eb70d2a8ab78e619a9a88 |
| /download: HTML table 1 | GSE153697 | 0.03 | 1978f83e8dd5eb4bb7242234beb2da2b |
| /download: HTML table 1 | GSE162975 | 0.13 | 9c93f6456368e55e923bfefef8045ae5 |
| /download: HTML table 1 | GSE164551 | 0.2 | f90e895bb8e22b1d497c40adb9df315b |
| /download: HTML table 1 | GSE168940 | 0.82 | 4a95db75e941c0b553a44c8d20116f19 |
| /download: HTML table 1 | GSE169086 | 0.51 | 972e17f1ac36f7f90371342e12532d68 |
| /download: HTML table 1 | GSE187438 | 0.42 | 230aeb94215c37ca1ec7c254b14d728f |
| /download: HTML table 2 | Axi_DLBCL_PBMC_Pre integrated | 16.37 | 64ef717566b8814dcb286ccd295d8840 |
| /download: HTML table 2 | Axi_DLBCL_PBMC_Post integrated | 32.75 | d07636ea7e91080ba562f7c130e57d18 |
| /download: HTML table 2 | Axi_DLBCL_PBMC_Pre+Post integrated | 49.13 | b428cf6d686353f30781597ab9d222ab |
| /download: HTML table 2 | Axi_DLBCL_IP integrated | 35.59 | 271c7579e4daebfa1f35ab5da7bd19a3 |
| /download: HTML table 2 | Cilta_MM_PBMC_Pre integrated | 4.34 | 8e8dde1b3c9de841431e598a30947cfa |
| /download: HTML table 2 | Cilta_MM_PBMC_Post integrated | 6.55 | 872611d60df5cd5add0c56473fe2dbee |
| /download: HTML table 2 | Cilta_MM_PBMC_Pre+Post integrated | 10.88 | ed98a927d6763aecd10aa5c28e41158e |
| /download: HTML table 2 | Ide_MM_PBMC_Pre integrated | 8.13 | 15535faef00b5c14ac7553e7bf0f3b9c |
| /download: HTML table 2 | Ide_MM_PBMC_Post integrated | 15.86 | 04da6881cac74fc44bd77ba38d8d6705 |
| /download: HTML table 2 | Ide_MM_PBMC_Pre+Post integrated | 22.47 | 948d83cd5e7d7669b6011d956e73ae68 |
| /download: HTML table 2 | Ide_MM_BMMC_Pre integrated | 0.85 | a89af4dcc8b79504bd0e01c10f595a43 |
| /download: HTML table 2 | Ide_MM_BMMC_Post integrated | 15.38 | 9e5b2c43b6541c16dc4303b6734082ee |

**Observed fields**

- Antigen fields: Not observed in screened metadata
- HLA fields: Not observed in screened metadata
- HLA interpretation: `no HLA field observed`
- CAR/product/therapy fields in screened tables (not necessarily patient-level): `CAR-T Therapy`
- CAR product/construct fields on patient-level tables: Not observed in screened metadata
- CAR catalogue target fields: `Target`
- CAR catalogue target labels (not measured patient antigen levels): `Anti IL-13R' 2-CAR-T Cells`, `Anti-BCMA`, `Anti-BCMA & Anti-GPRC5D`, `Anti-CAR19/22`, `Anti-CD19`, `Tandem CD19/CD20`
- CAR product value examples: `Axi-cel Therapy`, `Cilta-cel Therapy`, `Clinical Trial`, `Ide-cel Therapy`, `Tisa-cel Therapy`
- Response endpoint fields: Not observed in screened metadata
- Response endpoint values: Not observed in screened metadata
- CRS/ICANS/toxicity fields: Not observed in screened metadata
- CRS/ICANS/toxicity values: Not observed in screened metadata
- Grade/severity fields: Not observed in screened metadata
- Grade/severity values: Not observed in screened metadata
- Timing/follow-up fields: Not observed in screened metadata

**Antigen measurement method and units**

No canonical v2 antigen-named measurement columns were observed.

- Explicit HTTP method/path endpoint pairs were not extractable from the accessible API documentation page.

### Open CAR-T single-cell atlas

- Landing page/API: https://zenodo.org/records/22903018
- Access status: `record_api_reachable`
- Parsed public HTML/API/download tables: 0
- Separately downloaded metadata files: 0
- Patient-level metadata found: `False`
- H5AD obs-only range extraction: `patient_identifier_field_missing`
- Full H5AD downloaded: `False`
- Expression matrix X read: `False`
- HTTP range bytes transferred: 13,631,488 (13 MiB)
- Unique patients in selected obs metadata: not available (no patient identifier field in this H5AD)
- Patient-field conflicts across cells: not available
- Title: An open CAR-T single-cell atlas to enable in-depth characterization and rational engineering of CAR-T products
- DOI: 10.5281/zenodo.22903018
- Access right: open
- License: cc-by-4.0

**Zenodo record file inventory (inventory only; no large H5AD payload download)**

| File | Size (bytes) | Checksum | Eligible small metadata file |
|---|---:|---|---|
| Atlas_integ_scArches_FINAL_V5.h5ad.gz | 2730041601 | md5:15963e8123ddaa954d1a83a2ad7a4e09 | No |
| Seurat_merged_With_Celltypist_V5.h5ad.gz | 5268438008 | md5:b6d883ea4f50f7ee98733da166714fea | No |
| Python_scVI_adata_big_V4_state4.h5ad.gz | 2424128609 | md5:820f733164800bc1b9d04b84780c71c3 | No |
| Python_scVI_adata_big_V4_state4_Normalized.h5ad.gz | 5058500147 | md5:7ce93d47e62206156751bda3dcf5663c | No |
| scVI_hub_adata.h5ad | 15470172725 | md5:0bf2ec99e8fa9be7f6e37be2d345399d | No |
- No downloadable patient/clinical metadata table was identified and parsed.

**Directly range-read cell-level categories from uncompressed scVI-Hub H5AD obs (not patient-level)**

- Cell metadata rows represented: 414619
- Product annotation values (cell-level): `Pt245 (n=14117)`, `Peak_Phase (n=9779)`, `LiX_ac47 (n=9169)`, `Exp2_Exp2_JUN (n=8621)`, `Remission_Phase (n=8552)`, `LiX_ac37 (n=8169)`, `D10 (n=7907)`, `D10_d7 (n=7582)`, `D18 (n=7526)`, `LiX_ac54 (n=7134)`, `Infusion_Product (n=6936)`, `Pt253 (n=6882)`, `D18_d7 (n=6862)`, `LiX_ac33 (n=6803)`, `LiX_ac36 (n=6738)`, `LiX_ac40 (n=6725)`, `LiX_ac57 (n=6698)`, `CART_D1_Z_CD19_Stim (n=6418)`, `LiX_ac45 (n=6204)`, `CART_D1_28Z_CD19_Stim (n=6187)`, `Exp2_Exp2_Control (n=6157)`, `LiX_ac28 (n=6012)`, `LiX_ac39 (n=5996)`, `D14 (n=5985)`, `NHL_7_IP_GE (n=5337)`, `LiX_ac49 (n=5277)`, `Pt110 (n=4807)`, `CLL_1_d21_GE (n=4791)`, `LiX_ac30 (n=4674)`, `LiX_ac29 (n=4434)`
- Product_norm annotation values (cell-level): `Goo_Pt_245 (n=14117)`, `LiX_PP (n=9779)`, `LiX_ac47 (n=9169)`, `Lyn_Exp2_JUN (n=8621)`, `LiX_RP (n=8552)`, `LiX_ac37 (n=8169)`, `Rod_D10 (n=7907)`, `Rod_D10_d7 (n=7582)`, `Rod_D18 (n=7526)`, `LiX_ac54 (n=7134)`, `LiX_IP (n=6936)`, `Goo_Pt_253 (n=6882)`, `Rod_D18_d7 (n=6862)`, `LiX_ac33 (n=6803)`, `LiX_ac36 (n=6738)`, `LiX_ac40 (n=6725)`, `LiX_ac57 (n=6698)`, `Bor_D1_Z_CD19_Stim (n=6418)`, `LiX_ac45 (n=6204)`, `Bor_D1_28Z_CD19_Stim (n=6187)`, `Lyn_Exp2_Cont (n=6157)`, `LiX_ac28 (n=6012)`, `LiX_ac39 (n=5996)`, `Rod_D14 (n=5985)`, `She_NHL_7_IP (n=5337)`, `LiX_ac49 (n=5277)`, `Goo_Pt_110 (n=4807)`, `She_CLL_1_d21 (n=4791)`, `LiX_ac30 (n=4674)`, `LiX_ac29 (n=4434)`
- Timepoint values: `NA (n=405071)`, `Infusion (n=9548)`
- Study/origin values: `Li_X_Cancer_Cell_letter_et_al (n=121921)`, `Boroughs_et_al (n=48493)`, `Rodriguez_Marquez_et_al (n=40095)`, `Sheih_et_al (n=40068)`, `Good_et_al (n=38088)`, `Haradvala_et_al (n=37160)`, `Li_X_et_al (n=25267)`, `Deng_et_al (n=24111)`, `Lynn_et_al (n=16072)`, `Wang_et_al (n=7554)`, `Xhangolli_et_al (n=6870)`, `Bai_et_al (n=6809)`, `Melenhorst_et_al (n=2111)`
- These are cell-level sample/product/study annotations; they are not patient identifiers or standardized CAR medicinal-product names.
- The Infusion timepoint label is not a CRS/ICANS onset or follow-up clock.

- Explicit HTTP method/path endpoint pairs were not extractable from the accessible API documentation page.


## 3. Zenodo-linked analysis workflow: documented schema, not direct payload extraction

- Linked repository: https://github.com/ML4BM-Lab/Functional-cart-atlas
- Schema inspection status: `linked_workflow_schema_found`
- Matching Zenodo file: `Python_scVI_adata_big_V4_state4.h5ad.gz`
- Matched file gzip-compressed: `True`
- Direct patient rows read from that compressed file: `False`
- Patient-level schema fields below were extracted from the linked analysis code; the compressed H5AD patient rows remain uninspected.
- Patient identifier field(s) in linked workflow: `Norm_Patient_Name`
- Patient metadata fields documented in linked workflow: `Norm_Patient_Name`, `ICANS_Grade_Range`, `Study`, `Age_Range`, `Sex`, `Disease_General`, `Disease_Specific`, `ScFv`, `CAR_Construct`, `CRS_Grade_Range`, `Time_Point_Ranges`, `STATUS`, `manual_celltype_annotation_high`, `Product_norm`, `orig_ident`, `Max_Response`, `Antigen`, `Stimulated`
- Product/construct fields documented: `ScFv`, `CAR_Construct`, `Product_norm`
- Toxicity fields documented: `ICANS_Grade_Range`, `CRS_Grade_Range`
- Response fields documented: `Max_Response`
- ICANS grade categories used in linked code: `0`, `1-2`, `3-4`
- Response-analysis categories used in linked code: `CR`, `NR`
- Costimulation domains recognized in linked code: `CD28`, `4-1BB`
- Patient-level grouping logic present: `True`
- Within-patient metadata consistency checks present: `True`
- CRS missingness handling explicitly noted: `True`
- Explicit v2 HLA-genotype fields in linked patient contract: `False`
- Explicit eight-antigen surface panel fields in linked patient contract: `False`

**Field provenance by linked script**

| Source script | Patient ID | Metadata fields | Response alias | Filter |
|---|---|---|---|---|
| `Article/3_Plotting/3.6_Supplementary/3.6.11_Supplementary_Notes/3.6.11.2_Supplementary_Note_2/01_Prepare_ICANS_Data.py` | Norm_Patient_Name | Norm_Patient_Name, ICANS_Grade_Range, Study, Age_Range, Sex, Disease_General, Disease_Specific, ScFv, CAR_Construct, CRS_Grade_Range, Time_Point_Ranges, STATUS, manual_celltype_annotation_high | — | {} |
| `Article/3_Plotting/3.7_Additional_Scripts/IP_Composition_Patient_Analysis.py` | Norm_Patient_Name | Norm_Patient_Name, Product_norm, orig_ident, Max_Response, Antigen, Time_Point_Ranges, STATUS, Stimulated | Max_Response | {'Antigen': 'Blood', 'Time_Point_Ranges': 'Infusion_Product', 'STATUS': 'DISEASE', 'Stimulated': 'NO'} |

The linked workflow's Antigen field is used with the filter value Blood; this is sample/source metadata, not evidence of a measured tumor-antigen panel. Its Time_Point_Ranges filter selects Infusion_Product; this is an infusion-product sample category, not proof of a pretreatment tumor specimen or a CRS/ICANS onset/follow-up timestamp.

The linked analysis uses Max_Response and a response analysis subset with CR and NR categories; the source code does not document a response assessment day/date. It defines ICANS_Grade_Range categories as 0, 1-2, and 3-4, but the retrieved scripts do not establish an ASTCT grading standard/version or a time-to-toxicity field. The CRS_Grade_Range field is referenced, while the code explicitly notes CRS missingness overlaps with ICANS missingness and excludes CRS from imputation.

The Zenodo record contains the compressed file matching the patient-level workflow's expected uncompressed basename. The linked scripts document the fields they select and aggregate, including patient identifier, CAR construct/ScFv, CRS/ICANS grades and response. The code defines `CR`/`NR` as response-analysis categories and recognizes `CD28`/`4-1BB` when deriving costimulation from `CAR_Construct`. These categories and code paths are schema/source-logic evidence only, not verified per-patient observations. This is schema evidence from the linked analysis code; the compressed H5AD rows were not downloaded or directly parsed, so value completeness, missingness and patient-level row counts remain unverified against that specific Zenodo payload.

The separately range-inspected uncompressed `scVI_hub_adata.h5ad` is a different file in the same Zenodo record. Its `obs` group exposes cell-level product/timepoint/study/barcode annotations but no patient identifier or CRS/ICANS endpoint columns. It must not be used as a substitute for the patient-level V4 file.

## 4. Exact v2 compatibility determination

| v2 criterion | ImmunoCAR Atlas | Open CAR-T single-cell atlas |
|---|---|---|
| Patient-level records | Not observed / not established | Not observed / not established |
| All eight direct surface antigens on percentage scale | Not observed / not established | Not observed / not established |
| Both required HLA genotype/dosage fields | Not observed / not established | Not observed / not established |
| CAR product/construct field | Not observed / not established | Not observed / not established |
| Evidence mapping product to legacy CARv1/v2/v3 | Not observed / not established | Not observed / not established |
| Clinical response endpoint field | Not observed / not established | Not observed / not established |
| Explicit pretreatment/baseline specimen or visit field | Not observed / not established | Not observed / not established |
| Response endpoint assessment day/date field | Not observed / not established | Not observed / not established |

A cohort is not declared v2-compatible merely because it contains CAR-T patients, single-cell measurements, or clinical annotations. The same patient-level table must contain the required feature, product, timing, and endpoint fields together; observations spread across separate tables do not count as a complete contract. This screening does not convert RNA expression into antigen percentage-positive or HLA genotype.

## 5. CRS/ICANS toxicity-pathway assessment

| Toxicity criterion | ImmunoCAR Atlas | Open CAR-T single-cell atlas |
|---|---|---|
| Patient-level records | Not observed / not established | Not observed / not established |
| CRS endpoint | Not observed / not established | Not observed / not established |
| ICANS endpoint | Not observed / not established | Not observed / not established |
| Grade/severity field | Not observed / not established | Not observed / not established |
| Onset/follow-up timing | Not observed / not established | Not observed / not established |
| CAR product/construct | Not observed / not established | Not observed / not established |

- ImmunoCAR Atlas: **INSUFFICIENT_FIELDS_IN_SCREENED_METADATA**.
- Open CAR-T single-cell atlas: **INSUFFICIENT_FIELDS_IN_SCREENED_METADATA**.

Even when all field-level toxicity columns are present, this screening alone is not sufficient for clinical validation. Endpoint grading standard (for example ASTCT), onset window, follow-up completeness, competing events, product/construct details, cohort independence, access authorization, and independent validation performance must be verified.

## 6. Data access, license and download boundary

- Only small, discoverable metadata/clinical/annotation files were eligible for download; no standalone clinical metadata table was found among the Zenodo record files or ImmunoCAR catalogue downloads.
- Large expression matrices and sequencing/raw-data formats were excluded by filename and size rules.
- Zenodo access right and license are reported only when returned by the record API.
- A publicly reachable page or file is not by itself a redistribution license or permission for PHI processing.
- The screening stores file sizes and SHA-256 fingerprints, not patient-level row values or raw clinical files in the report.

## 7. Gate status

| Gate | Result from this screen |
|---|---|
| ImmunoCAR Atlas patient-level metadata | Not established |
| Zenodo atlas patient-level metadata | Not established |
| ImmunoCAR Atlas complete legacy-v2 metadata contract | INCOMPLETE_ON_AVAILABLE_METADATA |
| Zenodo atlas complete legacy-v2 metadata contract | INCOMPLETE_ON_AVAILABLE_METADATA |
| ImmunoCAR Atlas CRS/ICANS field-level structure | INSUFFICIENT_FIELDS_IN_SCREENED_METADATA |
| Zenodo atlas CRS/ICANS field-level structure | INSUFFICIENT_FIELDS_IN_SCREENED_METADATA |
| Clinical validation or treatment-decision use | Not established by metadata screening |

## 8. Reproducibility

- Screening script version: `1.1.0`.
- ImmunoCAR landing-page SHA-256: `abbc413a9a8b5dd57ad9beda6a0ede7fe5000fe1491107c11c9fcf5b95043dd4`.
- Zenodo API response SHA-256: `e61cd999f41fea8d570b9491d51a93f9b55a29d960c5896621f2b040685b1b62`.
- Full machine-readable table/field inventory: `immunocar_atlas_screening.json` in the workflow artifact.
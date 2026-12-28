# P0-02 — Remediation status for the 11 ImmunoCAR Atlas HTTP 500 pages

Assessment date: 2026-12-18
Branch: security/stage-9-hardening

## Executive result

The 11 failed Atlas detail pages were not all equivalent. A fallback through the original public repositories recovered bounded GEO sample metadata for three GEO series covering six Atlas page entries. The fallback is now implemented as a reproducible script and wired into the Atlas screening workflow.

This resolves the upstream Atlas-page dependency for those six entries at the metadata-index level. It does **not** create six complete patient-level clinical cohorts and does not close the CellForge v2 validation gate.

| Atlas entries | Alternate route | Verified result | Model-use limitation |
|---|---|---|---|
| GSE267097 Axi-cel and Tisa-cel (2) | NCBI GEO family SOFT | HTTP 200; 49 sample metadata records. The already audited author-derived table contains 51 analysis patients with response labels. | PBMC immune-cell composition, not the v2 antigen/HLA panel. Original GitHub data repository did not declare a redistribution license; source files are not copied into a distributable package. |
| GSE234261 Cilta-cel and Ide-cel (2) | NCBI GEO family SOFT | HTTP 200; 100 sample metadata records. The metadata includes timepoint, tissue, cell type, age/sex characteristics and references to single-cell/surface-proteome data. | No explicit response, CRS/ICANS, HLA or calibrated eight-antigen patient panel in the GEO sample-characteristics fields. GEO corresponds to the first sequencing run, not the full later Rade cohort. |
| GSE274187 Clinical-Trial and Ide-cel (2) | NCBI GEO SuperSeries and child subseries GSE246342/GSE274185 | HTTP 200; 23 parent sample records, with 18 and 5 in the child series respectively. Parent and child records overlap and must not be added together. | Patient/individual labels, tissue and timepoint metadata are present; no explicit patient response or CRS/ICANS endpoint was found in the screened sample characteristics. |
| Melenhorst et al. Nature (1) | Zenodo record 6567602 | Public record, CC-BY-4.0, CITE-Seq/CyTOF archive listed at 1.8 GB. | Describes two CLL patients with long-term remission; insufficient sample size and disease context for independent clinical validation. The large archive was not downloaded in this audit. |
| DRYAD (1) | Dryad DOI 10.5061/dryad.1rn8pk0x4 | Landing page lists a 5.65 GB Seurat RDS and an 11.25 KB README. The tested direct file-stream request returned HTTP 403; the page states that file downloads require login. | Record metadata is identified, but the file payload has not been ingested. It is a paediatric B-ALL CD19 CAR-T study, not a feature-compatible validation cohort for v2. |
| CARPALL (1) | EGA dataset EGAD00001010018 | EGA record and 66-sample inventory are public; access is controlled through DAC EGAC00001003069. | Patient-level files require an authorized access request and approval. No attempt was made to bypass access controls. |
| Michael Rade Cilta-cel and Ide-cel (2) | Zenodo record 14732727; partial first-run GEO record GSE234261 | The full processed multi-omic dataset is identified; the linked repository states access is restricted under GDPR. GSE234261 provides a public first-run subset. | Full cohort remains unavailable without the repository's authorized data-access process. The first-run GEO subset is not a substitute for the complete cohort. |

## Direct fallback retrieval evidence

The bounded GEO SOFT retrieval was run from the connected research workstation on 2026-12-18. All five accession files returned HTTP 200:

| GEO accession | Compressed bytes | Expanded bytes | Sample records | Compressed SHA-256 |
|---|---:|---:|---:|---|
| GSE267097 | 7,001 | 169,317 | 49 | 2a69e77774e1e74cbe6898e0f38fe705801723a558b8f91234da6fa4bbdc3b90 |
| GSE234261 | 10,474 | 438,687 | 100 | 8f66fe3848f655897a6ab72cc0db2602517c37bce8d791700970970d8d2d4b208360a |
| GSE274187 | 4,816 | 101,773 | 23 | 20545e78ddf3007665b60ba48a37795bb2dbb822250da12dfe10d963c76f50b6 |
| GSE246342 | 5,289 | 83,461 | 18 | 802721f5a374a325acc600a28984714c48cfc466956fb8c4600b175fb39386e3 |
| GSE274185 | 3,446 | 25,967 | 5 | bae09daebccf8d3c5b40ceed4ddfd9d8db30dd2ea735369daeaf77eadf311392 |

The script `scripts/audit_atlas_geo_fallback.py` now repeats this retrieval with:
- 5 MiB compressed and 25 MiB expanded per-record limits.
- SHA-256 hashes for compressed and expanded content.
- Field inventories rather than raw sample/patient rows.
- No expression matrices, FASTQ/BAM payloads, or raw clinical outcome rows.
- Tests for sample parsing, patient-value suppression and bounded gzip expansion.
- A dedicated GitHub Actions step and evidence artifact.

## CellForge v2 clinical validation: not closed

The latest CI model-release evidence reports that CellForge v2 was trained on 1,000 **synthetic simulator** rows; its held-out ROC-AUC of 0.7376 is an engineering smoke-test metric, not biological evidence. The model registry remains research-only, with independent validation not established and clinical use prohibited.

A separate real-data PBMC immune-composition experiment is available:
- Primary cohort: 51 patients (37 responders, 14 non-responders).
- External Haradhvala cohort: 20 patients (10 responders, 10 non-responders).
- Best pre-specified feature set in the current run: external AUC 0.73, bootstrap 95% CI 0.48–0.94; balanced accuracy 0.55 and specificity 0.20.
- This is exploratory and too imprecise/weak at the fixed 0.5 threshold to claim clinically useful validation. It does not validate v2.

The v2 feature contract requires a patient-level, pre-treatment, feature-compatible table containing all eight antigen expression values, HLA genotype/dosage, CAR type/construct and linked response outcomes. The public fallback sources above do not provide that joined table. CRS/ICANS/ICAHT require separately defined, adjudicated, time-bounded endpoints and independent validation; they cannot be inferred from generic toxicity or timepoint annotations.

## Required external gates

1. Obtain authorized patient-level data from the CARPALL DAC and the Michael Rade data holders, or another independently validated cohort with the exact target/product/assay/outcome fields.
2. Seek author/institution access to feature-compatible CD19 antigen-flow and clinical-outcome data; public publications alone do not provide the matched patient-level table required for training/validation.
3. Re-specify the predictor as target- and construct-specific before validating it. A general eight-antigen maximum and generic CARv1/v2/v3 labels are not a defensible substitute for the cognate target and actual clinical product.
4. Pre-register cohort inclusion, timepoint, endpoints, missingness, split and performance criteria; keep an untouched independent site/cohort for external validation.
5. For CRS, ICANS and ICAHT, obtain sufficient event-level data with grading system, onset/assessment timing, follow-up and adjudication.

## Source records

- NCBI GEO: GSE267097, GSE234261, GSE274187, GSE246342 and GSE274185 (family SOFT).
- Melenhorst Zenodo: https://zenodo.org/records/6567602
- Dryad: https://datadryad.org/dataset/doi:10.5061/dryad.1rn8pk0x4
- CARPALL EGA: https://www.ega-archive.org/datasets/EGAD00001010018
- CARPALL DAC: https://www.ega-archive.org/dacs/EGAC00001003069
- Michael Rade Zenodo: https://zenodo.org/records/14732727
- Michael Rade code/data-access note: https://github.com/fraunhofer-izi/Rade_et_al_CAR_2025

**Decision:** The Atlas 500 issue is bypassed for the three public GEO series (six Atlas page entries) and the fallback is now automated. The other three Atlas entries (CARPALL and the two full Rade therapy entries) still require authorized access or are only partially represented by public first-run metadata. The clinical validation issue remains open; CI success, synthetic metrics and sample metadata alone cannot make it pass.

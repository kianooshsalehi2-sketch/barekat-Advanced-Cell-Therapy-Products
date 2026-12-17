# CellForge TRL-5 Gate Execution Report — 2026-12-17

## Decision

**Whole-product TRL 4 remains accepted. TRL 5 is not accepted.** This report distinguishes implementation and CI evidence from biological validation, real-user demonstrations and target-environment security evidence. No synthetic data or publication-level aggregate counts are treated as patient-level clinical validation.

## Gate-by-gate result

| Gate | Status | Verified position |
|---|---|---|
| Independent multicenter, assay-matched response validation | BLOCKED | GSE325315 is a same-center 91-patient study; the 35-patient Cohort-3 result is weak (ROC-AUC 0.616, 95% CI 0.404–0.808; specificity 0.20) and non-promotable. No second patient-level, pre-infusion plasma cfRNA CAR-T response cohort with verified access was staged. |
| Independent clinical CRS, ICANS and ICAHT cohorts | BLOCKED | The available sources are small, imbalanced, modality-incompatible, metadata-only or lack outcome crosswalks. CRS, ICANS and ICAHT are separate endpoints and cannot be pooled. |
| Relevant research-environment demonstration with real users | NOT STARTED | No verified sessions with three real research users or recorded task/feedback evidence exists. A protocol is prepared; actual participation must be performed by real users. |
| Operations, recovery, security and independent penetration testing | PARTIAL | Exact-head CI (two trigger paths) passed 9/9 jobs, including 206 passing unit tests (1 skipped), Docker, ZAP API scan and Compose integration. The ZAP scan is automated/OpenAPI-driven, not an independent authenticated penetration test. No production recovery drill or signed independent pen-test report exists. |
| Application-layer PHI encryption and key management | BLOCKED | Existing database/object payloads are currently plaintext; PHI/staging/production remain fail-closed. No live PHI is authorized. Key management, ciphertext migration and target-environment verification must be completed before enabling the capability. |

## Biological data evidence and constraints

### Response
- GSE325315 contains 91 axi-cel patients in three study cohorts (28, 28, 35) from one institution. Cohort 3 is a same-institution holdout, not multicenter external validation.
- The CellForge Cohort-3 holdout is n=35, ROC-AUC 0.616 (95% patient-bootstrap CI 0.404–0.808), balanced accuracy 0.52, sensitivity 0.84 and specificity 0.20. It remains research-only and blocked from promotion.
- The peer-reviewed 2026 cfRNA article uses the same 91-patient Dana-Farber study; it does not create an independent second validation cohort.
- GSE290722 is baseline PBMC single-cell RNA/TCR, not plasma cfRNA. Intake mapped 32/32 baseline sample aliases to 156,548 cell IDs with 100% metadata coverage. Published labels are LtR=13, R=8 (Relapsed), NR=8 and Unknown=3. Cross-study overlap and feature/cell-type harmonization remain pending.
- GSE273170 lists 81 GEO samples but only 10 public subject aliases versus 50 patients in the publication. The 40-patient discrepancy is a blocker.
- GSE248835 and the Moffitt GSE153437/GSE153438 series are tumor-tissue expression, not direct cfRNA validation.
- GSE241783 is registered as an infusion-product single-cell candidate only. Sample-level patient/outcome mapping and data-use approval are pending; its modality is not plasma cfRNA.

### Toxicity

Two additional multicenter clinical sources have been identified, but neither has been acquired at patient level:
- **CIBMTR CD19 cohort:** a 2026 registry publication describes 927 patients across 87 US centers, with ASTCT-graded CRS and ICANS outcomes. It is a strong candidate for external clinical endpoint evaluation after patient-level access is approved; it is not a biomarker assay dataset and is not currently staged in CellForge. [Publication](https://pubmed.ncbi.nlm.nih.gov/42537846/).
- **BCMA ICAHT cohort:** a 2026 multi-institutional retrospective study includes 245 multiple-myeloma patients and reports cytopenia/ICAHT at D+21, month 3 and month 6. The underlying data are protected and are only available by reasonable request, subject to IRB approval, DUA and institutional policies. [Publication and data statement](https://pmc.ncbi.nlm.nih.gov/articles/PMC13781861/).
- **ImmunoCAR Atlas:** the public-facing portal lists 43 individual studies, 16 integrated AnnData objects and 59 total h5ad files across PBMC, bone marrow and infusion-product tissues. Its download page currently says downloads will be available soon; no h5ad files are staged. This is a cellular single-cell resource, not direct plasma cfRNA validation. [Download page](https://car-t-atlas.igib.res.in/download).

- GSE200296 includes 43 pre-infusion CD22 CAR-T product samples, with 40 CRS and only 3 no-CRS observations; unsuitable for stand-alone clinical event prediction.
- Haematologica's plasma-miRNA study describes 53 single-center patients (CRS grade ≥2: 16; any ICANS: 18; 49 evaluable for 12-month response). The staged NCBI BioSample audit has 61 unique patient codes, an unresolved 8-code discrepancy, and no patient-level miRNA expression matrix. The assay is miRNA, not mRNA cfRNA.
- JCI207142 reports 41 patients across three centers with serial post-infusion plasma WRS values. This is an early-monitoring candidate, not a pre-infusion predictor; the available supplemental rows have no verified patient identity crosswalk.
- GSE269379 is ICANS-enriched without adequate CAR-T-treated no-ICANS controls. GSE216005 has 22 metadata sample records, but patient/timepoint/grade/product attribution is unresolved.
- The 245-patient BCMA ICAHT study is a multi-institutional data-request candidate; its data availability statement requires IRB, DUA and institutional approval. CIBMTR 927/87 is a separate multicenter published CRS/ICANS candidate but patient-level access has not been verified. Neither cohort is currently acquired into CellForge.

## Operational and security evidence

The exact source revision `8839f39a317da79988b32b00a9866f3735a9bbc4` passed Push CI #781 and Pull Request CI #782 with all nine jobs on both trigger paths. The verified Compose workflow exercised PostgreSQL migrations, Redis/MinIO, API/worker, aggregate-only response evidence, non-root containers, Celery and object-storage round trips, and an 80-request/8-client aggregate API smoke test (0 failed requests; p95 12.108 ms / 12.789 ms on the two runs).

These tests do not establish an independent security certification, production availability, a production backup policy, a target-environment restore drill, or authenticated penetration testing. Those remain open.

## PHI boundary

New writes through the current feature-branch ORM and patient-object APIs use AES-256-GCM authenticated encryption with context-bound AAD; HMAC-SHA-256 blind indexes support exact-match patient lookups, and batch identifiers are encrypted before Celery publication. Alembic revision 007 and the object-store migration utility are implemented, and staging/production startup fails closed until database and object migration checkpoints are present and a Secrets Manager key ring is retrievable. However, any legacy rows or objects remain plaintext until those migrations are executed against the actual environment. No AWS target key hierarchy, real staging/production migration, key rotation/recovery drill or independent security review has been verified. Do not process live PHI or enable a PHI-bearing deployment.

## What must happen before TRL-5 acceptance

1. Obtain a licensed, patient-level, independent multicenter pre-infusion plasma cfRNA CAR-T response dataset; pre-register the analysis; verify patient overlap and endpoint/assay compatibility; score once on a locked cohort.
2. Obtain adequately powered, separate cohorts for CRS, ICANS and ICAHT with harmonized definitions, time origin, grading, product, timepoint and controls. Resolve the specific source crosswalks before any model fitting.
3. Conduct a frozen-build research-user pilot with at least three real users and two sessions per user; archive anonymized task results and feedback.
4. Perform independent authenticated penetration testing, an incident-response tabletop, backup restoration and target-environment RPO/RTO evidence.
5. Implement field/object encryption, blind indexes, controlled key storage and rotation, migrate all existing database/object-store values, verify restoration with rotated keys, and complete an independent deployment review before enabling PHI.

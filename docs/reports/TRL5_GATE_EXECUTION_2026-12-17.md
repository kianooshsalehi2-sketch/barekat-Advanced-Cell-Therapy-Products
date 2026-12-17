# CellForge TRL-5 Gate Execution Report — 2026-12-17

## Decision

**Whole-product TRL 4 remains accepted. TRL 5 is not accepted.** The current feature branch has strong software integration evidence, but five TRL-5 gates require more than a passing CI run: an independent assay-matched response cohort, adequately powered separate toxicity cohorts, real research users, independent security/operational review and verified production-grade key management.

## Gate-by-gate result

| Gate | Status | Verified position |
|---|---|---|
| Independent multicenter, assay-matched response validation | BLOCKED | GSE325315 remains a single-center 91-patient plasma cfRNA cohort; the 35-patient Cohort-3 holdout is not a multicenter external cohort (ROC-AUC 0.616, 95% CI 0.404–0.808; specificity 0.20). No second patient-level pre-infusion plasma cfRNA cohort has been staged. |
| Independent clinical CRS, ICANS and ICAHT cohorts | PARTIAL | JCI207142 provides 41 anonymous post-infusion WRS/CRS/ICANS supporting-value rows from a three-center study and a reproducible exploratory analysis. It is not independent validation, has only seven ICANS-positive observations and lacks patient/site/product crosswalk. The 245-patient BCMA-ICAHT dataset remains a protected data request. CIBMTR's 927-patient publication is aggregate-only; its individual patient-level data are explicitly unavailable. |
| Relevant research-environment demonstration with real users | NOT STARTED | Pilot protocol and blank 6-session × 7-task CSV template are prepared. No verified sessions with three real researchers, consent, task observations or user feedback exist. |
| Operations, recovery, security and independent penetration testing | PARTIAL | Exact-head CI run 49943480707 passed all 9 jobs; Full Compose, backup/restore, Celery/MinIO, non-root services, dashboard E2E and API performance smoke all passed. ZAP had no Medium/High alert entries, but one Low timestamp alert remains. Independent authenticated penetration testing and target-environment DR evidence are still missing. |
| Application-layer PHI encryption and key management | PARTIAL | AES-256-GCM field/object encryption, HMAC blind indexes, key-version envelopes, encrypted Celery batch IDs, migration 007 and object migration tooling are implemented and covered by tests. No real AWS KMS/Secrets Manager key hierarchy, historical data migration or key recovery drill has been executed in the target environment. |

## Biological data evidence and constraints

### Response
- GSE325315 contains 91 axi-cel patients in three study cohorts (28, 28, 35) from one institution. Cohort 3 is a same-institution holdout, not multicenter external validation.
- The CellForge Cohort-3 holdout is n=35, ROC-AUC 0.616 (95% patient-bootstrap CI 0.404–0.808), balanced accuracy 0.52, sensitivity 0.84 and specificity 0.20. It remains research-only and blocked from promotion.
- The peer-reviewed cfRNA article uses the same Dana-Farber cohort; it is not a second independent response cohort.
- GSE290722 is baseline PBMC single-cell RNA/TCR, not plasma cfRNA. Intake mapped 32 baseline aliases to 156,548 cells; cross-study patient overlap and feature/endpoint harmonization remain pending.
- GSE273170 lists 81 GEO samples but only 10 public subject aliases versus 50 patients described in the publication. The 40-patient discrepancy remains a blocker.
- GSE307358 contains four paired PBMC RNA-seq samples from two patients and belongs to the same JCI207142 paper. It is mechanistic context, not an independent response or toxicity cohort.
- GSE248835 and Moffitt GSE153437/GSE153438 are tumor-tissue expression, not direct pre-infusion plasma cfRNA validation.

### CRS, ICANS and ICAHT

**JCI207142 WRS supporting values**
- The JCI article describes a 41-patient plasma WRS cohort recruited across three centers. The CI downloader pins the publisher workbook by byte-size and SHA-256 and emits 41 source-ordered anonymous observations. The workbook does not supply publisher patient IDs or row-level center/product/indication mapping.
- CellForge now contains `scripts/analyze_jci207142_wrs.py` and runs it in CI after the downloader. A 5,000-replicate deterministic row-level bootstrap of the 41 source rows gives post-infusion WRS vs CRS grade Spearman rho=0.663 (95% CI 0.460–0.797; 5,000 valid replicates) and vs ICANS grade rho=0.563 (95% CI 0.349–0.717; 4,999 valid replicates).
- Exploratory apparent AUCs are CRS grade≥2: 0.818 (22 positive/19 negative; 5,000 valid bootstrap replicates); CRS grade≥3: 0.905 (9/32; 5,000); any ICANS: 0.931 (7/34; 4,996 valid). These are apparent discrimination estimates from the same supporting values underpinning the source publication, not an independent replication or prospective validation. Only seven ICANS-positive observations are present.
- WRS is measured after infusion; post-infusion discrimination cannot establish a pre-infusion predictor. The anonymous row keys cannot support center-held-out validation or cross-study patient de-duplication. The report is explicitly prohibited from model training/promotion and clinical use.

**Other toxicity sources**
- **CIBMTR CD19 cohort:** 927 patients across 87 US centers provide useful aggregate ASTCT-graded CRS/ICANS incidence context. However, the publication's data-availability statement explicitly says individual patient-level data are not available. This is not a requestable patient-level validation dataset.
- **BCMA ICAHT cohort:** a 2026 multicenter retrospective study includes 245 multiple-myeloma patients (early-line n=69; late-line n=176) with cytopenia/ICAHT outcomes at D+21, month 3 and month 6. De-identified data may be available by reasonable request subject to IRB, DUA and institutional approval; no individual-level file has been received.
- **GSE200296** has 43 CD22 CAR-T product samples with 40 CRS vs 3 no-CRS observations, too imbalanced for stand-alone event prediction.
- **Haematologica plasma-miRNA** describes 53 single-center patients, but the staged BioSample audit has 61 unique sample codes and no patient-level expression matrix; the 8-code discrepancy is unresolved.
- **ImmunoCAR Atlas** provides interactive browse/search and study-level analyses across 43 datasets and 16 integrated atlases, with approximately 5.7M cells. The download page lists 59 h5ad objects with MD5 labels but still displays "Downloads will be available soon"; no bulk h5ad binary has been acquired/checksum-verified by CellForge. It is cellular single-cell RNA (PBMC, marrow and infusion product), not plasma cfRNA.

## Exact-head engineering evidence

GitHub Actions PR run [49946482395](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49946482395) on commit `f6ced8c24c6860a46e29196120bea4f4f83ea06d` completed **9/9 jobs successfully**:
- Unit tests: **225 passed, 1 skipped**.
- Lint, static security/dependency audit, OpenAPI-driven ZAP, Docker build, dashboard browser/accessibility, TRL-5 simulation validation and real-data cohort audit: PASS.
- Full Compose: PASS. It exercised PostgreSQL migration, backup/restore into a separate database, API readiness, aggregate-only research response, non-root API/worker, worker liveness, Celery and MinIO round trips.
- Database restore: 39,694-byte backup; SHA-256 `b0e6448f10b8e0d6c438156db3390c97cabb0e17c7d3848288997b23834d5c34`; Alembic revision and patient-row count matched after restore.
- Performance smoke: 80/80 successful requests, 8 concurrent clients, 0 failures, median 16.035 ms, p95 20.225 ms, max 23.290 ms and 471.016 requests/s on the ephemeral CI stack.
- ZAP alert inventory: no Medium/High vulnerability alert entries; one Low Timestamp Disclosure - Unix alert and three informational alert entries (4xx response, authentication request identified, non-storable content). The ZAP insight panel's Medium-level 4xx percentage insight is a scan statistic, not a vulnerability alert. This automated OpenAPI-driven scan is not an independent authenticated penetration test.
- pip-audit found zero known vulnerabilities in 72 scanned dependency records at scan time. Bandit reported two Low notes (B404/B603) in the subprocess-based validation runner; no Medium/High findings.

This exact-head run includes the JCI207142 WRS analysis step in the real-data audit, and the CI artifact `jci207142-wrs-real-cohort` was produced (artifact ID 17067871380, 1,167,735 bytes). Performance and backup/restore evidence were also archived as artifacts (IDs 17068136713 and 17067639121). These checks do not prove production availability, off-site immutable backup, target-environment RPO/RTO, a signed independent penetration test or regulatory certification.

## PHI boundary

New writes through the feature-branch ORM and patient-object APIs use AES-256-GCM with context-bound AAD; HMAC-SHA-256 blind indexes support equality lookups without plaintext patient IDs, and batch IDs are encrypted before Celery publication. Alembic revision 007 and the object-store migration utility are implemented. Staging/production startup fails closed until database and object migration checkpoints exist and the Secrets Manager key ring is retrievable.

However, no target AWS KMS/Secrets Manager secret, policy separation, real staging/production data migration, key rotation/recovery drill or independent security review has been verified. Legacy records remain unencrypted until the migration is executed against the actual environment. Do not process live PHI or enable a PHI-bearing deployment.

## Research-user pilot preparation

The protocol and blank CSV scaffold at `data/trl/TRL5_RESEARCH_USER_SESSION_TEMPLATE.csv` are committed. The rows contain placeholders only and are not user-study evidence. Real recruitment, institutional approval, participant consent, session execution, anonymized review and evidence hashing remain required.

## What must happen before TRL-5 acceptance

1. Obtain a licensed, patient-level, independent multicenter pre-infusion plasma cfRNA response dataset; pre-register the endpoint and feature contract; verify subject overlap and score once on a locked cohort.
2. Obtain adequately powered, separate CRS, ICANS and ICAHT clinical cohorts with harmonized definitions, time origin, grading, product, timepoint and controls. The 245-patient BCMA ICAHT source requires a formal data request plus IRB/DUA approvals.
3. Conduct a frozen-build research-user pilot with at least three real users and two sessions per user; archive anonymized task results and feedback.
4. Commission an independent authenticated penetration test, conduct an incident-response tabletop, and perform a target-environment backup restore with measured RPO/RTO.
5. Provision managed KMS/Secrets Manager key hierarchy, run database/object migrations in a controlled staging copy, test key rotation/recovery and obtain independent security sign-off before enabling PHI.


## Additional external-cohort acquisition research — 17 December 2026

- **Dutch CD19/axi-cel cohort:** de Boer et al. report a population-based cohort of 245 R/R LBCL patients across seven adult CAR-T centers, with external validation of CAR-HEMATOTOX for clinically significant neutropenia, early/late N-ICAHT, severe infection and survival. This cohort is now registered in data/real/candidate_studies.json as a request-only candidate. It is not a CellForge validation result. The public review did not confirm row-level data access permission or day-level platelet coverage; both must be requested and verified before T-ICAHT analysis. Sources: https://pubmed.ncbi.nlm.nih.gov/40668622/ and https://pmc.ncbi.nlm.nih.gov/articles/PMC12848356/.
- **T-ICAHT research utility:** src/barekat_cell_therapy/research/icaht.py provides a non-API, research-only implementation of the public Shouval Lab R-code README, with boundary and input tests. The published article table and public README/R code differ on late-window minimum observation count and strict/inclusive thresholds. Each output carries the selected rule variant and a hematology-adjudication flag. This does not resolve the clinical definition or prove validation. Source: https://github.com/Shouval-Lab/T-ICAHT-Grading.
- **No gate is promoted:** no row-level Dutch data, IRB/DUA authorization, real-user pilot, independent penetration test, target-environment key-management or recovery evidence has been produced by these additions. Whole-product TRL 4 remains accepted; TRL 5 remains NOT ACCEPTED.


## Haradhvala label-semantics hold — 17 December 2026

The Haradhvala/GSE197268 derived baseline feature export remains quarantined. The 2022 source study and the 2025 follow-up describe three outcome categories: long-term responder (LtR), relapsed (R), and non-responder (NR). The 20-row derived table has only binary R/NR labels. The AmitLab external-test notebook maps R=1/NR=0 but does not define the clinical meaning of R; the 2025 follow-up explicitly defines R as relapsed. No row-level mapping has been verified from the 20 pseudonymous baseline aliases to all three source categories. Consequently, CellForge's Haradhvala workflow now performs only a schema/feature-compatibility audit: 14 exact-name PBMC columns are shared with GSE267097, but no model fitting, predictions, AUC or external-performance claim is produced. The source notebook records Product codes GIL=0 and NOV=1; the per-patient product mapping still needs supplement reconciliation. Sources: https://www.nature.com/articles/s41591-022-01959-0 ; https://www.nature.com/articles/s41467-025-59904-x ; https://github.com/AmitLab/CAR_T/blob/main/fig4/prediction_notebooks/CAR_T_experiment_rev.ipynb.


## Additional independent toxicity-cohort candidates — 17 December 2026

- **Cell Therapy Consortium late cytopenia:** the 2026 Blood Advances study includes 444 patients across eight centers; 307 had complete hematologic data and 103 met the authors' late neutropenic ICAHT definition. Crucially, the authors explicitly state that granular platelet counts were insufficient to assess thrombocytopenic ICAHT. It is a candidate for a separate late-neutropenia/overall cytopenia research track, not T-ICAHT validation. The paper also describes intermittent laboratory data and nonrandom missingness. Sources: https://pmc.ncbi.nlm.nih.gov/articles/PMC13584100/ and https://pubmed.ncbi.nlm.nih.gov/42341321/.
- **Irajizad et al. pre-infusion proteomics:** a 2026 medRxiv preprint reports 98 prospectively followed patients at two centers (39 plasma discovery samples at MD Anderson, 59 serum test samples at Moffitt), with locked external test AUCs of 0.76 for grade >=2 CRS and 0.67 for grade >=2 ICANS. This is not a peer-reviewed CellForge validation. The authors state raw proteomics are available on reasonable request and planned for PRIDE deposition; no raw matrix has been acquired. Plasma/serum and site shift must be evaluated before any separate replication. Sources: https://www.medrxiv.org/content/10.64898/2026.03.29.26349664v2.full and https://pubmed.ncbi.nlm.nih.gov/41959837/.
- Both sources are now listed in the candidate registry and remain not acquired. The toxicity gate remains PARTIAL/BLOCKED; no model or gate was promoted.


## Priority T-ICAHT request candidates — 17 December 2026

The highest-priority platelet-specific source is now registered in the candidate catalog: Rejeski et al., Blood 2025, with a 744-adult development cohort across four centers and three separate external validation cohorts totaling 599 patients (Sheba NHL n=135; BCMA-MM n=191; adult/pediatric B-ALL n=273). The paper states that supporting data are available on reasonable request from corresponding author Roni Shouval subject to institutional and ethical approvals. No request has been sent and no patient-level data have been acquired. The 744-patient development cohort and the 599 external validation cases must remain separate. Sources: https://pmc.ncbi.nlm.nih.gov/articles/PMC12783514/ and https://github.com/Shouval-Lab/T-ICAHT-Grading.

A second request-only single-center cohort from CHU Rennes includes 169 adults with at least two blood tests per month for at least 90 days. Published analyses are ANC-based early/late ICAHT and ASTCT CRS/ICANS; platelet-series availability remains unverified. It is not yet a T-ICAHT validation set. Source: https://pmc.ncbi.nlm.nih.gov/articles/PMC13570221/.

The T-ICAHT utility is explicitly identified as a public R-code replication, not an article-adjudicated implementation. It now reports all material differences between the article's grading table/footnote and public code: early days 0-30 versus 0-37, short-recovery gap handling, strict versus inclusive thresholds, late qualifying observations, and overlapping day windows. The frozen request and validation checklist is at docs/research/T_ICAHT_DATA_ACCESS_AND_VALIDATION_PLAN.md. The toxicity gate remains PARTIAL/BLOCKED.


## T-ICAHT source implementation pinned and reconciled — 17 December 2026

The public Shouval Lab README was fetched at immutable commit `138280d674cf3bc518057daae2f464b5f397ef4f`. Reconciliation found that the README imputes each missing interior day with the arithmetic mean of its nearest preceding and following observed platelet values, not linear interpolation. The research utility and boundary tests now use that endpoint-mean rule. The README also counts its preliminary late-window observation gate before applying `tt_pfs_d` censoring. CellForge deliberately applies the two-observation gate after censoring to prevent post-progression measurements from satisfying eligibility and exposes both pre/post-censor counts. It also rejects duplicate same-day rows rather than silently dropping the calendar day, as the public R code does. These source deviations are documented and every score output carries the pinned source commit and a hematology-adjudication flag. This utility remains research-only and is not an adjudicated clinical implementation.


## Automated security findings and disposition — 17 December 2026

Exact-head Push CI #953 and PR CI #954 both passed 9/9 jobs on `fb5ec2a39273a8b3139d39a48bcf34c007b5cbfc`. The point-in-time dependency audit scanned 72 installed packages and found zero known vulnerabilities. Bandit reported zero High/Medium and two retained Low findings (B404/B603) in the internal TRL-5 validation runner's fixed `sys.executable -m ...system_check` subprocess, using `shell=False`, fixed cwd, controlled env and timeout. These are documented, not suppressed.

ZAP's machine-readable report contains one Low Timestamp Disclosure alert with four instances; all four are numeric suffixes of public DOI strings (GSE273170, Dutch 245-patient cohort, T-ICAHT article, and the 444-patient consortium paper), not runtime timestamps. The alert is treated as a false positive with evidence and remains visible. ZAP also produced 131 Informational client-error probe instances (mostly unauthenticated 401/404 and invalid-method/input responses), two Authentication Request Identified instances and five Non-Storable Content notes caused by `no-store`. The ZAP insight panel reports about 98% 4xx responses, demonstrating that this automated run was predominantly unauthenticated probing; it is not evidence that authenticated role/project authorization paths have received a full penetration test.

The detailed disposition, exact identifiers, artifact links and residual coverage limits are documented in `docs/security/OWASP_BANDIT_FINDINGS_DISPOSITION_2026-12-17.md`. The operations/security gate remains PARTIAL; independent authenticated penetration testing, target-environment immutable-backup/RPO/RTO validation and an incident-response exercise remain outstanding.

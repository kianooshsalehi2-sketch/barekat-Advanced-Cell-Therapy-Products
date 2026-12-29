# CellForge TRL 5 — Comprehensive Current Assessment

> **Historical snapshot notice (2026-12-29):** this report is dated 2026-12-17 and describes an earlier authentication-enabled version. In the current dashboard-only branch, user accounts, login, and RBAC were removed. Current software verification must be rerun and access-control status should be recorded as unauthenticated/isolated; this historical snapshot does not claim that authentication is currently implemented.

**Assessment snapshot:** 2026-12-17  
**Branch:** `security/stage-9-hardening`  
**Snapshot commit:** `8da27ddbc0966074d8133a508191931ef1ba70f7`  
**Product scope:** integrated CAR-T research-software prototype only. This assessment is not a clinical-device conformity or clinical predictive-validity certification.

## Decision

**Overall TRL 5: NOT VERIFIED.** CellForge has substantial supporting engineering evidence, but the exit criterion for TRL 5—an end-to-end software system tested in a relevant environment and meeting predicted performance—is not fully demonstrated. The repository and CI provide a controlled simulated staging environment, not yet a real CAR-T research setting with representative users. NASA software TRL 5 expects end-to-end software elements interfaced with existing systems/simulations conforming to the target environment and documented performance in that relevant environment. See [NASA ESTO TRL criteria](https://esto.nasa.gov/trl/) and [NPR 7123.1D Appendix E](https://nodis3.gsfc.nasa.gov/displayDir.cfm?Internal_ID=N_PR_7123_001D_&page_name=AppendixE).

This assessment separates (A) integrated research-software maturity from (B) biological/clinical validity of each prediction model. The latter is not automatically a software TRL gate, but is a mandatory blocker for any claim that response/toxicity predictions are clinically valid or may guide care.

## Gate-by-gate assessment

Status meanings: **PASS** = completed evidence exists; **PARTIAL** = useful technical evidence exists but acceptance criterion is not fully met; **OPEN** = missing evidence or external activity; **BLOCKED** = cannot be honestly closed by code-only work.

| Gate / parameter | Current status | Evidence / gap | Closure evidence required |
|---|---|---|---|
| Scope and research-only controls | PASS | Model governance restricts v2 and toxicity simulations to research-only; production registry is null; clinician access and clinical-use flags are guarded. | Regression proof at release candidate, maintained governance consistency. |
| Integrated end-to-end API/model/storage/worker | PARTIAL | CI Docker smoke and Compose staging workflows exercise integrated stack. A prior staging run failed due to missing secure Redis URLs; staging Compose now explicitly injects Redis/Celery URLs using ephemeral high-entropy credentials. Latest workflows are running on the snapshot commit. | Latest push and PR CI runs must complete green; repeat at stable candidate commit. |
| Lint and unit/regression tests | PARTIAL | Prior PR CI on 9af620c passed; latest commit 8da27dd triggered new CI, still in progress at assessment capture. | Latest commit test/lint run success and artifacts recorded. |
| Dashboard/API access, audit, PHI encryption | PARTIAL | Current branch has no account/login/RBAC subsystem; public API exposure is a documented limitation. Audit and PHI encryption code remains; deployment and independent security evidence are still open. | Verify isolated network exposure, deployment key custody and external security assessment. |
| Dependency audit and static security scan | PARTIAL | Security PR and push checks on 9af620c passed; latest run is in progress. | Current head's audit and Bandit artifacts reviewed, no unresolved material findings. |
| Independent penetration test | OPEN / BLOCKED | Current pentest is an internal ASGI regression suite; documented limits exclude external infrastructure/cloud/host scope. | Independent qualified tester's signed report, scope, findings, retest, and closure evidence. |
| Data provenance and reproducibility | PARTIAL | PBMC research pipeline records sources, SHA-256, schemas, cohort counts and repeated source checks; public cohort CI checks have passed in prior runs. Dataset access/licensing and patient identity reconciliation remain dataset-specific. | Current-head reproducibility runs, manifest/source-rights audit, identity/overlap reconciliation. |
| Feature compatibility of public data with v2 | OPEN / BLOCKED | GSE267097/Haradhvala are immune-cell abundance/pathway features; GSE325315 is cfRNA; GSE248835 is pretreatment tumor NanoString transcriptomic expression. None directly provides the v2 joint inputs (measured antigen surface expression percentages, HLA genotype/dosage, CAR/product features) plus compatible outcome labels. The NanoString intake is intentionally a separate track. | An independently sourced patient-level cohort with joint compatible inputs, product metadata and response labels, or a separately specified/validated model architecture matching the available assay. |
| Independent external validation of v2 | OPEN / BLOCKED | v2 training/evaluation remains synthetic-schema evidence. The separate PBMC baseline does not validate v2. | Prespecified external validation on compatible independent patient cohort, patient identity reconciliation, CI intervals, subgroup and calibration analyses. |
| CRS / ICANS / ICAHT endpoint validation | OPEN / BLOCKED | No sufficient independent endpoint-specific cohorts are currently evidenced. Existing toxicity outputs are synthetic research simulations. | Adequately powered, patient-level, endpoint-specific cohorts with transparent endpoint definitions, timepoints, missingness and external validation. |
| Relevant research environment demonstration | OPEN / BLOCKED | Automated staging is simulated/ephemeral; no verified demo session with real intended research users has been recorded. | Protocol, versioned demo, executed workflow, traceable logs/output hashes, user feedback and signoff from real research participants. |
| Human factors / intended-user usability | OPEN / BLOCKED | No evidence of representative user testing or documented usability findings. | Research-user task study, issue log, acceptance and remediation evidence. |
| Operational reliability / recovery / monitoring | PARTIAL | Compose smoke and operational-recovery scripts exist; latest Compose run had failed at secure Redis configuration, now fixed in staging override. | Latest successful Compose/recovery run, repeated lifecycle tests, backup/restore and monitoring evidence in a representative environment. |
| PHI encryption and verifiable key management | PARTIAL | Application-layer keyring guards and test coverage exist; ephemeral test key is generated in CI. | Deployment target evidence for KMS/HSM or documented equivalent, rotation, access audit, backup/recovery, and key custody separation. |
| Performance predictions and relevant environment specification | PARTIAL | Synthetic CI metrics and latency criteria are prespecified; criteria have a revision disclosure in TRL.md. | Document target environment, representative workload, performance assumptions, margins and measured agreement. |
| User/maintenance documentation and traceable evidence | PARTIAL | Architecture/API/data/governance/TRL documents and CI artifacts exist; evidence links need current-head synchronization. | Consolidated release evidence index with exact SHA, run IDs, datasets, versions, artifacts and checksums. |
| Regulatory/clinical-use readiness | OUT OF SCOPE / NOT ESTABLISHED | No regulatory determination, clinical validation, or clinical utility established. | Regulatory and clinical governance pathway by qualified stakeholders; do not infer from software TRL. |

## Newly diagnosed CI failures and corrective changes

1. **Staging Compose Redis guard failure:** the application defaults for `REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` were loopback/no-auth values; staging security validator rejected them. Corrected `docker-compose.staging.yml` to route all three to the Compose Redis service and use the randomly generated `REDIS_PASSWORD` for the distinct Redis DBs 0/1/2.
2. **GSE248835 intake HTTP 404:** the series matrix URL used a generic filename; updated it to the platform-specific `GSE248835-GPL33963_series_matrix.txt.gz` path. GEO confirms GSE248835 uses platform GPL33963 and has 256 samples / 817 features; intake remains a separate transcriptomic track and explicitly does not claim direct v2 compatibility.
3. **Latest verification:** push CI and Security were initiated on snapshot commit `8da27dd`; PR CI/Security also queued/in progress at capture. Their final results are intentionally not marked passed in this report until completion.

## Current conclusion and mandatory release rule

- **Software integration maturity:** advanced, with meaningful test, provenance, internal security, Docker and staging evidence; current head verification still pending.
- **Integrated research-software TRL 5:** **NOT VERIFIED** because real relevant-environment user demonstration and operational evidence are not established.
- **v2 predictive/clinical validity:** **NOT ESTABLISHED**; v2 remains `research_only`.
- **External signoffs:** cannot be fabricated or substituted with internal automation. Any such criterion remains open until the underlying activity and evidence actually exist.

A future assessment may close a gate only by attaching executed evidence—not by adding a test plan or changing a status label.

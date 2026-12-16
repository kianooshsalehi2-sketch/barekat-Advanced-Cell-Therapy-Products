# CellForge TRL 4 Acceptance Matrix

**Assessment date:** 2026-12-17  
**Target:** TRL 4 — integrated research-stage software prototype validated in a controlled laboratory-like environment  
**Current whole-product decision:** TRL 4 accepted for the complete declared research, engineering and in-silico simulation product on source revision `9cb86ac468869cfe18ab7f2f73c2e698eacd69fd`; this does not imply clinical predictor, biological efficacy or GMP validation  
**Explicit exclusions:** clinical prediction, patient-care decisions, GMP manufacturing, live PHI processing and production deployment

**Current gate: PASSED for the whole declared CellForge research product** on source revision `9cb86ac468869cfe18ab7f2f73c2e698eacd69fd`. Both [Push CI #747](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49916278125) and [Pull Request CI #748](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49916292551) completed all nine jobs successfully on that exact SHA. Evidence includes 176 passing unit tests (1 skipped; browser E2E ran separately), Ruff, static/dependency security, OWASP ZAP API scan, dashboard browser E2E/accessibility, synthetic simulation/system/RBAC acceptance, real-data cohort audits/research baselines, Docker image build, and full Compose integration. Compose verified PostgreSQL migrations, Redis/MinIO readiness, API readiness, aggregate-only GSE325315 output without patient rows, Celery task/result-backend execution, and byte-for-byte MinIO/S3 round trips. The detailed product-scope mapping is in [the whole-product acceptance record](../reports/WHOLE_PRODUCT_TRL4_ACCEPTANCE_2026-12-17.md).

TRL 4 covers the complete declared research and engineering product: patient/HLA/antigen and CAR design workflows; simulation, model-candidate evaluation and explanations; explicit heuristic toxicity research outputs; illustrative process templates; public/de-identified cohort intake, provenance/QC, candidate research baselines and aggregate reporting; identity/RBAC/workspace/project/audit; dashboard, API, database, worker and object storage in a controlled laboratory-like environment. The response and toxicity models themselves remain exploratory or heuristic; no biological or clinical predictor is claimed as validated. Application-layer PHI encryption and verified key management remain incomplete; staging and production remain blocked.


## Current whole-product acceptance — 2026-12-17

The complete declared CellForge product scope is accepted at TRL 4, not merely an isolated API or infrastructure subsystem. The acceptance boundary is the full research-stage product described above. The working product is a research/engineering system; model candidates and heuristic outputs are managed and presented as research-only capabilities, not released patient-level predictions.

| Whole-product capability | Verification evidence | Result |
|---|---|---|
| Patient, HLA/antigen, CAR-design, therapy-plan and simulation flow | `tests/test_integration.py`, including patient creation, plan generation, model provenance, explanations, protocol template, evidence labels and clinical-use restrictions | Passed |
| Identity, roles, ownership, workspaces/projects and audit | Unit/API tests in `tests/test_security.py`, `tests/test_stage5_admin_workspaces.py`, `tests/test_stage5_migrations.py` and `tests/test_integration.py` | Passed |
| Public/de-identified real-data research path | Current real-data CI job validates staged cohorts, checksum/provenance, modality constraints, patient/sample mappings and reproducible baselines | Passed for declared intake/QC scope |
| Research model handling | GSE267097 reproducible baseline; GSE325315 locked same-institution holdout and hash-bound candidate artifact; promotion remains blocked | Passed as research workflow; no clinical model promotion |
| Toxicity and manufacturing boundaries | CRS/ICANS/ICAHT restrictions, heuristic toxicity status and non-GMP process-template flags are asserted in API/integration tests | Passed as restricted research/demo functionality |
| Dashboard | Dedicated browser E2E and accessibility test | Passed |
| Distributed service integration | Full Compose: PostgreSQL migrations, Redis, MinIO, API and Celery worker; broker/result round trip and S3 byte round trip | Passed |
| Code/security/build | Ruff, static/dependency audit, OWASP ZAP API scan and Docker build | Passed for automated baseline only |

The weak GSE325315 holdout (AUC 0.616; 95% patient-bootstrap CI 0.404–0.808; specificity 0.20) is deliberately kept non-promotable. CRS, ICANS and ICAHT prediction is not validated. The whole-product TRL 4 decision therefore qualifies the integrated research workflow, not those underlying clinical prediction claims.

The least-mature-function rule is applied to functions claimed as operational within the frozen intended use. Here, the operational function is to ingest and qualify research data, orchestrate controlled simulation/analysis, manage candidate artifacts, preserve provenance/access controls, and return traceable research outputs. Predictive clinical use, GMP manufacturing and live-PHI operation are explicitly outside this scope. Any expansion into those claims requires new evidence and reassessment.

## Acceptance criteria

| Gate | Evidence required | Evidence on historical acceptance revision | Historical status |
|---|---|---|---|
| 1. Intended use and boundaries | Frozen research-only use statement, input/output boundary, excluded clinical/GMP/PHI uses | README, architecture and model-governance documents state research-only use; inference and manufacturing outputs explicitly carry prohibitions | **Passed** |
| 2. Source and data integrity | Versioned source accessions, checksums, cohort maps, endpoint restrictions and reproducible intake checks | Real-data CI validates GSE267097, GSE325315, GSE248835, Moffitt, Haematologica, GSE200296, GSE269379 and GSE216005 with modality-specific restrictions | **Passed in CI** |
| 3. Research analysis reproducibility | Reproducible scripts, saved patient-level OOF predictions, metric reports, source/script/model hashes and explicit internal/external validation boundary | GSE267097 OOF evidence and artifact manifest; GSE325315 locked Cohort-3 holdout pipeline and hash-verified research candidate; CI run #49727378565 passed the real-data job | **Passed for research evidence** |
| 4. Core application integration | API, relational persistence, migrations, background worker and object storage start together in controlled environment | Full Compose run #49727378565 passed PostgreSQL/Redis/MinIO startup, migrations, bucket initialization, API readiness, aggregate validation endpoint and worker process check | **Passed at smoke-test level** |
| 5. Aggregate research API | Cohort validation endpoint serves aggregate metrics and provenance without patient-level prediction rows | Compose test verified GSE325315 aggregate endpoint and absence of patient-level rows | **Passed** |
| 6. Asynchronous worker execution | A real task is submitted through the broker, executed by the worker and returned through the result backend | Exact-head Compose run #49736809051 submitted the Celery task through Redis and received its result from the configured result backend | **Passed** |
| 7. Object-storage read/write | Upload and download a test object through MinIO/S3; verify bytes and reject local fallback | Exact-head Compose run #49736809051 verified byte-for-byte MinIO/S3 upload/download and an `s3://` location; production storage errors fail closed | **Passed** |
| 8. Integrated storage/worker workflow | API, database, worker and MinIO operate together with explicit test evidence | Exact-head Compose run #49736809051 started PostgreSQL, Redis, MinIO, API and worker; migrations, API readiness, aggregate endpoint, Celery and S3 round trips all passed | **Passed** |
| 9. Security baseline | RBAC and audit tests, rejection of weak production settings, fail-closed model release | Exact-head 117-test suite passed, including production configuration guards, model-release fail-closed behavior and production storage fail-closed tests | **Passed** |
| 10. Build and code quality | Docker image builds; lint and full unit suite pass on the same source revision | Exact-head run #49736809051 passed Ruff, 117 unit tests and Docker image build | **Passed** |
| 11. Controlled-environment evidence package | One identified commit, complete CI job results, Compose logs/artifacts, test-data classification and reproducible setup instructions | Exact-head PR run #49736809051 completed all six jobs successfully on `0d9d9b46673784ded53780a75d0c80c3da30ff6f`; real-data artifacts, Compose evidence and this matrix are retained | **Passed** |

## Latest controlled-environment execution (2026-12-16)

The push-triggered six-job CI run [#49733637845](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49733637845) completed successfully on source commit `14cedc5458960a345565c5e17b08695ace5f67d4`:

- 117 unit tests passed (4 warnings); Ruff lint passed.
- Docker image build passed; synthetic simulation validation passed as a software test.
- Real-data cohort audit and research baseline passed, including GSE325315 locked Cohort-3 holdout evaluation and cohort artifact generation.
- Full Compose integration passed: PostgreSQL/Redis/MinIO readiness, migrations, bucket initialization, API readiness, and aggregate GSE325315 response with no patient-level prediction rows.
- The dedicated integration verifier reported `{'celery': 'passed', 'object_storage': 'passed', ...}`; the Celery task was submitted through Redis and its result read from the configured result backend. MinIO/S3 upload/download passed byte-for-byte verification and returned an `s3://` object location.
- Production configuration and fail-closed storage tests are included in the 117-test green suite. Development Compose remained operational.

Historical note: at the time of this earlier execution, the exact branch head still required revalidation and the whole-product decision was TRL 3. This pending status is superseded by the final current-head acceptance below.

## Current engineering evidence

The six-job PR workflow #49727378565 on commit d116d49 completed successfully:

- 112 unit tests passed (4 warnings).
- Ruff lint passed.
- Docker image build passed.
- Synthetic simulation validation passed (software test only).
- Real-data cohort audit and research baselines passed.
- Full Compose integration passed: PostgreSQL, Redis and MinIO readiness; database migrations; bucket initialization; API readiness; aggregate GSE325315 report response without patient rows; worker process startup and clean shutdown.

This is meaningful TRL 4 engineering evidence, but it is not the final acceptance run for the current branch because subsequent commits added stricter production configuration checks, a Celery worker round-trip task, and a MinIO upload/download round-trip check.

## Final current-head acceptance

All mandatory TRL 4 gates passed on implementation commit `4f1d142b6d0e06bb63bbcb9d2aca4ed483b079ee` in PR CI run [#49863287460](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49863287460):

1. Exact source revision and full seven-job PR workflow: **passed**.
2. Celery task submitted through Redis and result retrieved from the configured result backend: **passed**.
3. MinIO/S3 object upload/download with byte-for-byte equality and no local fallback: **passed**.
4. Production configuration guards and fail-closed storage behavior, with development Compose remaining operational: **passed**.
5. README, TRL assessment and this matrix aligned to the validated source revision and evidence run: **updated**.
6. Aggregate research endpoints verified not to expose patient-level prediction rows; model outputs remain research-only: **passed**.

## Decision rule

TRL 4 is accepted for the bounded research-software product workflow on the exact implementation revision above. This does not qualify the biological models, establish independent multi-site predictive performance, authorize PHI processing, or imply clinical/GMP readiness. TRL 5 remains a separate gate requiring validation in a relevant target environment and additional product-specific evidence.


## Historical TRL 4 acceptance — 2026-12-16

**Historical decision: TRL 4 accepted for the bounded CellForge research-software prototype on the exact revision below. This decision must not be presented as acceptance of the current branch head.**

The exact current branch head at acceptance was `0d9d9b46673784ded53780a75d0c80c3da30ff6f`. GitHub Actions PR run [#49736809051](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49736809051) completed successfully on that exact SHA with all six jobs green:

1. Ruff lint — passed.
2. Unit tests — **117 passed, 4 warnings**.
3. Real-data cohort audit and research baseline — passed; all configured cohort intake, manifest/QC, locked GSE325315 Cohort-3 evaluation, research-only artifact checks and artifact uploads completed.
4. Docker build — passed.
5. Synthetic simulation validation — passed as a software test only.
6. Full Compose integration — passed; PostgreSQL/Redis/MinIO readiness, migrations, bucket initialization, API readiness, aggregate-only research endpoint, worker startup, Celery broker/result-backend round trip and MinIO/S3 byte-for-byte upload/download all passed.

The Compose verifier returned `celery: passed`, `object_storage: passed`, and an `s3://` object location. The aggregate endpoint test confirmed patient-level prediction rows are not returned. Production configuration and storage fail-closed guards are covered by the passing unit suite.

### CI workflow defect corrected

The previous real-data job wrote generated cohort/report files back to its own source branch. That mutated the validated branch head and caused follow-on bot-authored PR checks to end in `action_required` without jobs. Commit `0d9d9b4` removed the branch-write permission and automatic commit step. Research outputs remain available as workflow artifacts (eight artifact upload steps); CI now validates the source branch without mutating it. The branch head remained the exact tested SHA during acceptance.

### Scope and limitations

This acceptance is for an integrated research-stage software prototype validated in a controlled Compose environment. It does **not** establish clinical predictive validity, multi-site external model validation, patient-care suitability, GMP manufacturing readiness, live-PHI handling, production deployment or regulatory clearance. The exploratory GSE325315 holdout remains weak/non-promotable and all model promotion remains blocked. These scientific/product limitations do not negate the bounded software-integration TRL 4 result, but they prevent any broader clinical or biological maturity claim.

The PR remains Draft and unmerged; `main` was not changed.


## Current-head TRL 4 acceptance — 2026-12-16

**Decision: TRL 4 accepted for the bounded CellForge research-software prototype** on implementation commit `269b3b75398aea6d18f3beb13cbab7d73bc7b677`. The seven-job Pull Request CI run [#673](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49853919690) completed successfully on that exact commit. All jobs passed: Unit Tests; Ruff Lint; TRL-5 simulation-validation (software simulation only); Dashboard browser E2E and WCAG accessibility; real-data cohort audit and research baseline; Docker build; and Full Compose integration.

### Current-head evidence

- **Unit and security tests:** 141 passed, 1 skipped. The suite covers authentication, RBAC, audit events, administrator user lifecycle, account deactivation and token rejection, owner-scoped Workspace/Project controls, cross-project access denial, production configuration guards, model-release fail-closed behavior, and storage fail-closed behavior.
- **Code quality and browser workflow:** Ruff reported “All checks passed”; dashboard inline JavaScript syntax passed; the real-browser admin/workspace/project lifecycle and axe-core WCAG 2.1 A/AA audit passed (1 E2E test passed).
- **Real-data evidence:** immutable data checks, GSE267097 patient-level research baseline and GSE325315 subject reconciliation/Cohort-3 locked evaluation passed. Cohort metadata and reports for the configured orthogonal and toxicity-candidate datasets were audited and uploaded as workflow artifacts. These artifacts remain research-only; metadata-only or unsuitable cohorts were not promoted into predictive training.
- **Containerized integration:** PostgreSQL, Redis and MinIO started; readiness checks, Alembic migrations, bucket initialization, API and worker startup all passed. The GSE325315 aggregate endpoint returned the expected research report without patient-level prediction rows. The Celery task completed a Redis broker/result-backend round trip. MinIO/S3 upload and download matched byte-for-byte and returned an `s3://` location; local fallback was not used.
- **Build and simulation:** Docker image build passed. The simulation acceptance run passed its software-level end-to-end plan, RBAC matrix and concurrent-request checks; this is not clinical-model validation.

### TRL 4 scope and exclusions

This acceptance covers an integrated, controlled-environment research-software prototype for public/de-identified cohort intake, provenance/QC, aggregate research reporting, CAR-T workflow simulation, authenticated dashboard, API/database, asynchronous worker and object storage. It does **not** establish clinical predictive validity, independent multi-site model validation, patient-care suitability, GMP manufacturing readiness, live-PHI handling, production deployment or regulatory clearance. The GSE325315 Cohort-3 cfRNA result remains exploratory and non-promotable; CRS, ICANS and ICAHT predictors are not validated, and no production-approved clinical model exists. The PHI encryption/key-management gate continues to block staging and production.

The branch remains `data/real-cohort-ingestion`; PR #1 is open and Draft. The `main` branch has not been modified or merged.


## Final exact-head revalidation — 2026-12-16

The documentation synchronization commit `d73c0ce4312eb623eceedc24ce1c5fe5f0369d05` was validated by the complete seven-job PR workflow [#49865037191](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49865037191), which completed successfully on that exact SHA. It includes all application/test code from implementation revision `4f1d142b6d0e06bb63bbcb9d2aca4ed483b079ee`; only README and TRL acceptance documentation was synchronized in `d73c0ce`.

All seven jobs passed: Unit tests; Lint; Real-data cohort audit and research baseline; TRL-5 simulation validation (software validation only); Docker build; Dashboard browser E2E and accessibility; Full Compose integration smoke test.

The Compose run verified infrastructure readiness, migrations, bucket initialization, API/worker startup, API readiness, aggregate-only cohort output without patient-level prediction rows, Celery task/result-backend execution, and MinIO/S3 byte-for-byte upload/download. The exact-head run is the current controlling engineering evidence.

**Final decision:** TRL 4 accepted for the bounded research-software workflow described above. PHI encryption/key management and independent biological validation remain explicit restrictions; they do not authorize staging/production, clinical, or GMP use.

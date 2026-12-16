# CellForge TRL 4 Acceptance Matrix

**Assessment date:** 2026-12-16  
**Target:** TRL 4 — integrated research-stage software prototype validated in a controlled laboratory-like environment  
**Current whole-product decision:** TRL 3; TRL 4 gate is not yet accepted  
**Explicit exclusions:** clinical prediction, patient-care decisions, GMP manufacturing, live PHI processing and production deployment

TRL 4 is assessed only for the declared research software workflow: public/de-identified cohort intake, provenance and QC, aggregate research reporting, CAR-T workflow simulation, and the integrated API/database/worker/object-storage prototype. This scope does not claim that any biological model is clinically valid.

## Acceptance criteria

| Gate | Evidence required | Current evidence | Status |
|---|---|---|---|
| 1. Intended use and boundaries | Frozen research-only use statement, input/output boundary, excluded clinical/GMP/PHI uses | README, architecture and model-governance documents state research-only use; inference and manufacturing outputs explicitly carry prohibitions | **Passed** |
| 2. Source and data integrity | Versioned source accessions, checksums, cohort maps, endpoint restrictions and reproducible intake checks | Real-data CI validates GSE267097, GSE325315, GSE248835, Moffitt, Haematologica, GSE200296, GSE269379 and GSE216005 with modality-specific restrictions | **Passed in CI** |
| 3. Research analysis reproducibility | Reproducible scripts, saved patient-level OOF predictions, metric reports, source/script/model hashes and explicit internal/external validation boundary | GSE267097 OOF evidence and artifact manifest; GSE325315 locked Cohort-3 holdout pipeline and hash-verified research candidate; CI run #49727378565 passed the real-data job | **Passed for research evidence** |
| 4. Core application integration | API, relational persistence, migrations, background worker and object storage start together in controlled environment | Full Compose run #49727378565 passed PostgreSQL/Redis/MinIO startup, migrations, bucket initialization, API readiness, aggregate validation endpoint and worker process check | **Passed at smoke-test level** |
| 5. Aggregate research API | Cohort validation endpoint serves aggregate metrics and provenance without patient-level prediction rows | Compose test verified GSE325315 aggregate endpoint and absence of patient-level rows | **Passed** |
| 6. Asynchronous worker execution | A real task is submitted through the broker, executed by the worker and returned through the result backend | A bounded Celery integration smoke task and broker round-trip verifier have been added; latest CI has not yet completed this test | **Pending** |
| 7. Object-storage read/write | Upload and download a test object through MinIO/S3; verify bytes and reject local fallback | Compose verifier now performs upload/download and fails if the storage service silently falls back to local disk; latest CI pending | **Pending** |
| 8. Integrated storage/worker workflow | API, database, worker and MinIO operate together with explicit test evidence | Prior Compose run proves startup and API availability; new worker and object-storage round-trip checks are queued in the latest run | **Pending** |
| 9. Security baseline | RBAC and audit tests, rejection of weak production settings, fail-closed model release | RBAC/audit and model-governance tests passed in prior run; production configuration guards now also reject debug mode, disabled audit, local storage, HTTP S3 endpoints and default object-store credentials | **Pending latest CI** |
| 10. Build and code quality | Docker image builds; lint and full unit suite pass on the same source revision | Docker build, Ruff and 112 unit tests passed on the prior validated source snapshot; new tests and integration verifier require a green run on current HEAD | **Pending latest CI** |
| 11. Controlled-environment evidence package | One identified commit, complete CI job results, Compose logs/artifacts, test-data classification and reproducible setup instructions | Run #49727378565 passed all six jobs on commit d116d49; it predates the additional Celery/MinIO round-trip and production-config hardening changes | **Partial** |

## Current engineering evidence

The six-job PR workflow #49727378565 on commit d116d49 completed successfully:

- 112 unit tests passed (4 warnings).
- Ruff lint passed.
- Docker image build passed.
- Synthetic simulation validation passed (software test only).
- Real-data cohort audit and research baselines passed.
- Full Compose integration passed: PostgreSQL, Redis and MinIO readiness; database migrations; bucket initialization; API readiness; aggregate GSE325315 report response without patient rows; worker process startup and clean shutdown.

This is meaningful TRL 4 engineering evidence, but it is not the final acceptance run for the current branch because subsequent commits added stricter production configuration checks, a Celery worker round-trip task, and a MinIO upload/download round-trip check.

## Mandatory remaining work before declaring TRL 4

1. Obtain a full green CI run on one exact current branch commit, including all six jobs.
2. Confirm the Compose verifier successfully executes a Celery task through Redis and reads its result from the configured result backend.
3. Confirm the Compose verifier writes and reads an object through MinIO/S3 and fails if local fallback is used.
4. Confirm production configuration tests reject insecure defaults while the development Compose environment remains functional.
5. Update this matrix and the top-level TRL assessment with the exact passing commit and run URL.
6. Perform a final review that no patient-level records are exposed by aggregate research endpoints and that all model outputs remain research-only.

## Decision rule

Do not change the whole-product TRL to 4 until every mandatory item above has passed on the same source-code revision and the evidence package has been reviewed. A green simulation-only test, a green unit suite on SQLite, a successful Docker build, or a running worker process alone is not sufficient.

Even after TRL 4 is accepted, TRL 5 remains a separate gate requiring validation in a relevant target environment and additional product-specific evidence. No clinical or GMP claim follows from either software maturity level.

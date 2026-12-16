# CellForge TRL 4 Acceptance Matrix

**Assessment date:** 2026-12-16  
**Target:** TRL 4 — integrated research-stage software prototype validated in a controlled laboratory-like environment  
**Historical subsystem decision:** bounded TRL 4 was accepted on commit `0d9d9b46673784ded53780a75d0c80c3da30ff6f`; this is not a current-head acceptance and does not imply clinical, biological or GMP validation  
**Explicit exclusions:** clinical prediction, patient-care decisions, GMP manufacturing, live PHI processing and production deployment

**Current gate:** Revalidate all applicable criteria on the exact current branch head. Since the historical acceptance commit, the branch has changed CAR target-selection behavior, CAR evidence metadata, dashboard authentication and tests. Until a full green exact-head CI run and evidence review are complete, the current whole-product assessment remains TRL 3. Application-layer PHI encryption and key management are not implemented; a code-level gate blocks staging and production startup, and the security acceptance criteria remain open. The historical matrix below records what passed on its stated revision only.\n\nTRL 4 is assessed only for the declared research software workflow: public/de-identified cohort intake, provenance and QC, aggregate research reporting, CAR-T workflow simulation, and the integrated API/database/worker/object-storage prototype. This scope does not claim that any biological model is clinically valid.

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

During the successful real-data job, the workflow generated and pushed a follow-on data-only commit `fb40cb9af1435071d75607afb718d30bd826c7c1` (six generated cohort/data snapshot files; no application source, tests, CI workflow, or documentation changes). GitHub created a PR check for that bot-authored commit, but it ended `action_required` without starting jobs; the push-triggered green run above is on `14cedc5`, not on the newer branch HEAD. Therefore this is a complete green validation of the hardened source revision, but the exact current branch head still requires one final CI run before TRL 4 can be accepted. The whole-product decision remains TRL 3 until that run and the final review are complete.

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

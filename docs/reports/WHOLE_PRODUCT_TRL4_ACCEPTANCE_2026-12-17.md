# Whole-product TRL 4 acceptance record — 2026-12-17

## Decision

**CellForge 0.3.0 is accepted at whole-product TRL 4 for its declared research, engineering and in-silico simulation intended use.** This is a system-level technology-readiness decision for the complete integrated research product, not a declaration that its biological predictors are clinically valid.

- Evaluated source revision: `9cb86ac468869cfe18ab7f2f73c2e698eacd69fd`.
- Push workflow [CI run #747](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49916278125): all 9 jobs passed.
- Pull-request workflow [CI run #748](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49916292551): all 9 jobs passed on the same SHA.
- Unit suite: **176 passed, 1 skipped**; dashboard browser/E2E/accessibility checks ran in their dedicated job.
- The controlled Compose path passed with PostgreSQL migrations, Redis, MinIO, API and Celery worker. A real task was submitted through the broker and retrieved from the result backend; an object was uploaded to MinIO/S3 and downloaded byte-for-byte.

## Declared whole-product intended use

CellForge is a research and engineering platform for CAR-T design workflows, public/de-identified cohort analysis, in-silico therapy simulation, exploratory response/toxicity research, aggregate reporting and traceable experiment management. TRL 4 covers the complete software product and its controlled research environment:

1. User identity, role-based access, owner-scoped workspaces/projects and audit visibility.
2. Research patient profiles, HLA and antigen-expression records, CAR target/design workflows and therapy-plan orchestration.
3. In-silico response simulation, candidate-model evaluation, explanations and research narratives with explicit evidence-status metadata.
4. CRS, ICANS and ICAHT exploration with separate endpoint/data-readiness constraints. Current toxicity outputs are heuristic/demo outputs, not validated patient-outcome predictors.
5. Illustrative process/manufacturing workflow templates, explicitly not GMP batch records or release authorization.
6. Public/de-identified cohort registration and intake, source provenance, checksums, modality-specific QC, patient/sample reconciliation, candidate research baselines and aggregate-only validation APIs.
7. Dashboard, REST API, relational persistence, migrations, asynchronous execution, object storage, metrics and Docker Compose deployment in a controlled test environment.

This is the entire currently declared CellForge product scope. Predictive model qualification is not silently included: response and toxicity models remain research candidates or illustrative heuristics, visibly marked as such, and are not permitted to drive patient care. The product-level TRL 4 claim is for the integrated research workflow that manages, executes, audits and presents these capabilities within those boundaries.

## Acceptance evidence

| Product area | Evidence in the current repository and CI | Disposition |
|---|---|---|
| Product/API integration | `tests/test_integration.py` exercises patient creation, therapy planning, model-backed simulation, explanation, protocol output, research-only status flags, RBAC and audit. | Passed |
| Identity and project isolation | Unit/API tests cover role grants, administrator lifecycle, workspace ownership, project scoping, cross-project denial, audit visibility and migration preservation. | Passed |
| Data integrity and research provenance | The real-data CI job validates immutable source snapshots and runs modality-specific intake/QC for GSE267097, GSE325315, JCI207142-WRS, GSE248835, Moffitt subseries, Haematologica 2026, GSE200296, GSE269379 and GSE216005. It uploads cohort artifacts without pooling distinct modalities. | Passed for the declared research-intake scope; cohort-specific scientific restrictions remain |
| Response-analysis workflow | GSE267097 research baseline: 52 patients (38 R / 14 NR), ROC-AUC 0.8083, bootstrap 95% CI 0.664–0.933. GSE325315 raw-count workflow reconciles 91 subject aliases/libraries/GSMs and evaluates the locked same-institution Cohort-3 holdout. | Reproducible research evidence; no clinical model promotion |
| Negative/weak model evidence | GSE325315 Cohort-3: n=35, ROC-AUC 0.616 (95% patient-bootstrap CI 0.404–0.808), balanced accuracy 0.52, sensitivity 0.84, specificity 0.20, Brier 0.276. | Explicitly non-promotable; retained as a scientific limitation, not hidden or relabelled |
| Toxicity research | CRS/ICANS/ICAHT cohorts are separately registered and constrained by modality, label and comparator gaps. JCI207142-WRS is treated as post-infusion monitoring research, not a pre-infusion risk predictor. | Research intake/metadata and QC only; no validated toxicity predictors |
| Simulation and process outputs | Synthetic engineering cohort and simulation-validation job pass; API outputs explicitly carry research-only, heuristic, non-clinical and non-GMP statuses. | Passed as controlled software simulation, not biological efficacy evidence |
| Dashboard and accessibility | Dedicated Chromium browser E2E and accessibility job passed. | Passed |
| Distributed backend | Full Compose integration passed PostgreSQL migration/readiness, Redis, API, worker, Celery broker/result-backend round-trip and MinIO/S3 byte-for-byte object round-trip. | Passed |
| Build, code and security baseline | Ruff, Docker build, static/dependency audit and OpenAPI-driven OWASP ZAP API scan jobs passed. | Passed for automated baseline; not a certification or independent authenticated penetration test |
| Reproducibility | Both complete 9-job CI runs passed on the same identified source SHA `9cb86ac`. | Passed |

## How the whole-product decision is bounded

The product-level TRL is assessed against the declared intended use, not against an unclaimed clinical use. In the accepted scope, the critical function is the integrated research workflow: ingest and qualify research data, execute controlled simulations/analyses, manage candidate artefacts, preserve provenance and permissions, and return traceable aggregate outputs. Model endpoints with inadequate biological evidence are not treated as qualified prediction functions; their restrictions are part of the verified product behavior.

The lowest-maturity rule still applies to every function claimed as operational. If CellForge is later represented as a patient-level response predictor, CRS/ICANS/ICAHT risk predictor, GMP manufacturing tool or live-PHI system, this TRL 4 acceptance does not transfer to that expanded scope. Those functions require separate evidence and a new assessment.

## Explicit exclusions and remaining blockers

- No diagnosis, treatment selection, patient-care recommendation or autonomous therapy decision.
- No validated clinical response predictor; GSE325315 performance is weak and the GSE267097 result is a small single-cohort internal estimate.
- No independent multi-site, modality-matched validation for the cfRNA response model.
- No validated CRS, ICANS or ICAHT predictor; current toxicity outputs remain heuristic or research-only.
- No GMP qualification, controlled manufacturing batch record or manufacturing release authority.
- No live PHI processing or production/staging deployment. Application-layer PHI encryption at rest and verified key management remain unimplemented; production/staging are fail-closed.
- No independent authenticated penetration test, deployment-specific security review, complete operational threat model, incident-response exercise or production operations evidence.

These are TRL 5+ and/or separate scientific, clinical, regulatory and deployment gates; they are not waived by this TRL 4 decision. The automated ZAP/API scan is not a security certification.

## Final assessment

**Whole-product TRL 4: accepted** for the complete integrated CellForge research, engineering and in-silico simulation platform in a controlled laboratory-like environment, supported by the exact-head 9-job Push and Pull Request CI runs above. **TRL 5: not accepted.** Biological model validation, relevant-environment/stakeholder demonstration, production security and data-protection controls remain separate open gates.

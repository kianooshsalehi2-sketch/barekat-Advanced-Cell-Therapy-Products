# CellForge TRL 5 acceptance matrix

**Assessment baseline:** 2026-12-15  
**Product scope:** research-stage in-silico CAR-T design, response analysis and toxicity research. No clinical-use claim.

TRL 5 is a gate, not a project label. A feature being implemented or a report existing is not sufficient. Every critical requirement below needs a dated, reproducible artifact.

| Gate | Acceptance evidence | Current status | Remaining work |
|---|---|---|---|
| Intended-use and target environment | Signed scope, users, workflows, input/output contracts, operating constraints | In progress | Freeze the research decision-support use case and target deployment environment |
| Real-data provenance | Source URLs/accessions, file hashes, cohort map, endpoint definitions and access rights | Partial | Retrieve GSE325315; reconcile GSE267097 record count; resolve Haradhvala labels |
| Real-data processing | Versioned adapters, schema validation, patient-level grouping, missingness and QC reports | Partial | Execute both GEO downloaders and GSE200296 descriptive QC in CI; review hashes and sample mappings, then reconcile patient IDs and endpoint semantics |
| Real response model | Reproducible training, frozen features, patient-level validation and saved model metadata | Research baseline implemented; run not yet evidenced | Execute baseline CI, review metrics and independently validate |
| Model governance | Candidate-only training, source provenance, structured independent-validation report, patient-overlap check, metric CIs, model/report hashes, production fail-closed behavior | Implemented safeguard; validation gate not satisfied | Run governance tests in CI; retain no production model until independent validation is complete |
| Toxicity models | Separate CRS, ICANS and ICAHT endpoints with suitable positive/negative patient cohorts | Blocked | GSE200296 has only 3 published no-CRS controls; GSE269379 lacks suitable CAR-T no-ICANS controls; resolve GSE216005 access and patient-level cytopenia labels, then acquire independent adequate cohorts |
| External validation | Locked independent cohort, no patient overlap, harmonized endpoint and pre-specified metrics | Blocked | Reconcile GSE197268 labels or acquire/reproduce GSE325315 cohort-3 validation |
| Integrated application | Real-data input to model to API/database/storage/dashboard end-to-end | Partial | A read-only research cohort catalog API and tests are committed; implement and validate a modality-specific real-data analysis workflow before claiming end-to-end model integration |
| Relevant environment | Full Compose stack exercised with PostgreSQL, Redis/Celery and MinIO; target-like data workflow | Not demonstrated | Run and archive integration results against the complete stack |
| Security and governance | Auth/RBAC, audit, data protection, retention and threat-model evidence | Partial | Verify production settings and document the intended data-protection boundary |
| CI and release evidence | Lint, unit tests, real-data audit, model governance tests, model validation and Docker integration all green | Not evidenced on current PR | Enable/trigger Actions and archive successful run IDs/logs |
| Reproducibility | Versioned manifests, code revision, model hash, environment and complete validation report | Partial | Generate one release evidence bundle from a single tagged commit |

## TRL decision rules

- The former repository report evaluates a software pipeline on synthetic cohorts. That report can support a narrow software-simulation claim, but it does not establish biological predictive validity.
- A model trained on a real cohort with internal cross-validation is not independently validated.
- A cohort with missing, ambiguous or imbalanced labels cannot be promoted to training/validation merely because it is publicly downloadable.
- CRS, ICANS and ICAHT are separate endpoints and require separate evidence.
- Model training now creates candidates only. Production promotion requires an independently validated report hash and a matching model-artifact hash; absence of a qualifying model blocks production inference.
- The product-level TRL is the level supported by the least mature critical function within the declared product scope.

## Current decision

**Do not claim product TRL 5 yet.** The current conservative whole-product baseline remains TRL 3. The next measurable target is to complete the real-data response pipeline, validate the full Docker stack, and produce independent cohort evidence. Only after the relevant environment and end-to-end acceptance gates pass should the product be reassessed for TRL 5.

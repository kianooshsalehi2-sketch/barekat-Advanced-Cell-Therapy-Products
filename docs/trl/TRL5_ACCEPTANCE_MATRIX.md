# CellForge TRL 5 acceptance matrix

**Assessment baseline:** 2026-12-15  
**Product scope:** research-stage in-silico CAR-T design, response analysis and toxicity research. No clinical-use claim.

TRL 5 is a gate, not a project label. A feature being implemented or a report existing is not sufficient. Every critical requirement below needs a dated, reproducible artifact.

| Gate | Acceptance evidence | Current status | Remaining work |
|---|---|---|---|
| Intended-use and target environment | Signed scope, users, workflows, input/output contracts, operating constraints | In progress | Freeze the research decision-support workflow, roles, data boundary and target research deployment environment |
| Real-data provenance | Source URLs/accessions, file hashes, cohort map, endpoint definitions and access rights | Improved / partial | GSE325315 subject-alias-to-library-to-GSM mapping and pinned author-supplement PFS metadata are implemented with 91 unique aliases, 34 PFS events/57 non-events and source hashes; preserve the GSE267097 58-row versus 57-patient discrepancy |
| Real-data processing | Versioned adapters, schema validation, patient-level grouping, missingness and QC reports | Implemented; latest CI pending | Run the patient manifest and count-matrix checks on the latest head; inspect the saved manifest/reconciliation report and review any warnings |
| Real response model | Reproducible training, frozen features, patient-level validation and saved model metadata | Baseline completed; insufficient predictive evidence | Cohort-3 holdout (n=35) ROC-AUC 0.616 (95% bootstrap CI 0.404–0.808), AP 0.814, balanced accuracy 0.52, sensitivity 0.84, specificity 0.20, Brier 0.276. Do not promote. Any further model selection requires a new independent cohort; do not tune against the already examined Cohort-3 holdout. The author-normalized matrix passes the authors-compatible pandas audit with 91/91 sample coverage; keep it as a source audit asset while the CellForge baseline uses raw counts with fold-local TMM/log2-CPM to avoid fitting normalization across validation folds |
| Model governance | Candidate-only training, source provenance, structured independent-validation report, patient-overlap check, metric CIs, model/report hashes, production fail-closed behavior | Implemented safeguard; validation gate not satisfied | Keep this cfRNA model research-only; obtain multi-site independent validation before any production promotion |
| Toxicity models | Separate CRS, ICANS and ICAHT endpoints with suitable positive/negative patient cohorts | Blocked | GSE200296 has only 3 published no-CRS controls; GSE269379 lacks suitable CAR-T no-ICANS controls; GSE216005 patient-level cytopenia labels remain unresolved. A 41-patient, three-center post-infusion plasma WRS cohort (JCI207142) is now registered, but its supplemental patient-level measurements/timepoints must be extracted and audited; it is an early-monitoring candidate, not a pre-infusion predictor. Acquire independent adequate cohorts for each endpoint |
| External validation | Locked independent cohort, no patient overlap, harmonized endpoint and pre-specified metrics | Partial for same-site cohort holdout; external gate blocked | CellForge now reserves GSE325315 Cohort 3 (35 subjects) from feature selection/tuning. GSE248835 (ZUMA-7; 134 axi-cel and 122 SOC tumor NanoString profiles) is registered as a potential multi-center orthogonal signature-validation cohort, but its sample-level arm/EFS/censoring crosswalk is pending. Because it is tumor tissue rather than plasma cfRNA, it cannot directly validate the cfRNA classifier; GSE153437 (25 tumor RNA-seq samples) and GSE153438 (36 tumor NanoString samples) from Moffitt are also registered as related independent-center orthogonal candidates with neurotoxicity/durable-response annotations, but patient overlap between the assay subseries is unknown and they cannot be counted as two independent cohorts or used for direct cfRNA classifier validation |
| Integrated application | Real-data input to model to API/database/storage/dashboard end-to-end | Partial | A read-only aggregate validation endpoint has been added; validate the real-data-to-report-to-API path inside the full Compose environment and provide a user-facing research workflow |
| Relevant environment | Full Compose stack exercised with PostgreSQL, Redis/Celery and object storage; target-like data workflow | Infrastructure smoke test passed previously; real-data workflow not demonstrated end-to-end | Run the complete cfRNA analysis/report/API flow with the target-like Compose stack and archive logs/artifacts |
| Security and governance | Auth/RBAC, audit, data protection, retention and threat-model evidence | Partial | Verify production settings and document the intended data-protection boundary, retention/deletion and operational controls |
| CI and release evidence | Lint, unit tests, real-data audit, model governance tests, model validation and Docker integration all green | Full six-job run passed on baseline commit; latest audit update queued | Run #49538441635 passed Lint, 85 unit tests, real-data cohort audit/model baseline, Docker build, synthetic simulation validation and full Compose API/worker integration. Verify the newer pandas-based normalized-matrix audit commit in run #49539151515 and archive its result |
| Reproducibility | Versioned manifests, code revision, model hash, environment and complete validation report | Partial | Archive source hashes, generated manifest and validation report; bind the report to the exact code revision and runtime environment |

## Endpoint and cohort interpretation

The GSE325315 study defines responders as CR/PR by PET at one year or the latest available follow-up for participants with less than one year of follow-up. The authors' pinned supplement provides PFS event/time fields for all 91 samples. CellForge preserves them as source fields; the official overview notebook notes that `pfs_time_km_days` is capped for plotting. No survival model is fitted until the exact endpoint semantics are independently reviewed.

The patient manifest reconciles the public pseudonymous subject alias in each GEO sample title with the count-matrix library and Library name alias in the sample description. The 91 subject aliases, 91 matrix libraries and 91 GEO GSM accessions are required to be unique and to match one-to-one. This is public pseudonym reconciliation, not direct-identity linkage or medical-record review.

CellForge uses Cohorts 1+2 (56 participants) for discovery/model selection and holds Cohort 3 (35 participants) out until final evaluation. This is a patient-independent cohort holdout from the same institution, not multi-site external validation. The paper's own use of Cohort 3 to validate differential-abundance findings is separate from the CellForge classifier evaluation.

## TRL decision rules

- The former repository report evaluates a software pipeline on synthetic cohorts. That report can support a narrow software-simulation claim, but it does not establish biological predictive validity.
- A model trained on a real cohort with internal cross-validation is not independently validated.
- A cohort with missing, ambiguous or imbalanced labels cannot be promoted to training/validation merely because it is publicly downloadable.
- CRS, ICANS and ICAHT are separate endpoints and require separate evidence.
- Model training creates candidates only. Production promotion requires an independently validated report hash and a matching model-artifact hash; absence of a qualifying model blocks production inference.
- Cohort 3's same-institution holdout result must not be described as multi-site external validation.
- The product-level TRL is the level supported by the least mature critical function within the declared product scope.

## Current decision

**Do not claim product TRL 5 yet.** The conservative whole-product baseline remains TRL 3. The GSE325315 subject and PFS metadata reconciliation, raw-count cfRNA research pipeline, aggregate validation API and CI integration have been implemented. The first Cohort-3 result is weak (ROC-AUC 0.616 with wide confidence interval and 0.20 specificity), so the model is not eligible for promotion despite the successful six-job CI run. The author-supplement PFS fields are now reconciled, but no time-to-event model has been validated. Multi-site response validation, separate toxicity evidence and end-to-end relevant-environment demonstration remain outstanding.

# CellForge TRL 5 execution protocol

**Protocol revision:** 1.0  
**Prepared:** 2026-12-17  
**Current baseline:** whole-product TRL 4  
**Target:** TRL 5 for the declared research, engineering and in-silico simulation product  
**Use restriction:** research only; no diagnosis, treatment selection, patient care, GMP release, or live PHI.

This protocol freezes what must be demonstrated before a TRL 5 acceptance decision. A green CI run is necessary but insufficient. Every gate needs an immutable source revision, dated test evidence, a named reviewer role, and an explicit disposition.

## 1. Intended use and relevant environment

The target environment is a research group performing CAR-T cohort analysis, in-silico design/simulation, exploratory response/toxicity research, and traceable reporting. The workflow must be usable by a research scientist or bioinformatician without developer intervention.

The relevant-environment demonstrator must include:
- a researcher account with role-appropriate permissions;
- a project/workspace with audit trail;
- public/de-identified real cohort input and a separate synthetic engineering cohort;
- versioned preprocessing, QC, candidate model and report;
- PostgreSQL, Redis/Celery, MinIO/S3, API and dashboard operating together;
- report provenance (source, sample mapping, endpoint, code, environment and artifact hashes);
- a documented operator runbook, recovery procedure and known limitations.

No real patient identifiers or PHI may be used in the current demonstration. A future PHI-bearing deployment requires a separate data-protection and regulatory review.

## 2. Frozen end-to-end software acceptance

The CI Compose integration will exercise the following full path:
1. Acquire/verify public cohort files and source hashes.
2. Validate cohort manifests, identifier uniqueness, modality, timepoint, label availability and exclusion reasons.
3. Run only a model track permitted for that cohort; reject incompatible modalities and unresolved outcomes.
4. Save the aggregate result and hash-bound candidate artifact.
5. Start the controlled Compose stack, apply migrations, initialize object storage and start the API/worker.
6. Read the aggregate report through the authenticated research API and dashboard.
7. Verify that no patient-level prediction rows or clinical-use claim are exposed.

### Software gate thresholds

| Metric | Provisional TRL 5 acceptance threshold | Evidence |
|---|---:|---|
| Data source/file integrity | 100% of required source files pass SHA-256 and byte-count checks | Intake report + manifest |
| Sample accession uniqueness | 100% unique within each declared sample namespace | Cohort reconciliation report |
| Pipeline hard failures | 0 unhandled failures on the frozen acceptance cohorts | CI logs |
| Aggregate report contract | 100% correct required fields; zero patient-level rows | API + dashboard E2E |
| Celery task round-trip | 100% success for the defined integration smoke batch | Compose report |
| Object storage | 100% byte-for-byte equality for the test object set | Compose report |
| API reliability smoke | 80 requests, 8 concurrent clients, 0 failures | Performance artifact |
| API p95 latency | <= 2,500 ms for the aggregate validation endpoint in the GitHub-hosted CI environment | Performance artifact |
| Access-control tests | All positive and negative role/project tests pass | Unit/API suite |
| Security scan | No unresolved High findings; every Medium finding fixed or formally risk-accepted | SAST/DAST report + review record |
| Reproducibility | Identical source files and frozen software environment produce the same deterministic cohort manifest and matching report/artifact hashes | Reproducibility test |

The latency threshold is an engineering smoke threshold for a shared CI runner, not a production SLA. A relevant-environment performance qualification needs a separately measured target hardware profile, workload, duration, and capacity envelope.

## 3. Biological evidence gates (separate endpoint and assay tracks)

No model may be called externally validated unless the evaluation cohort is independent at the patient level, the data use is permitted, the target endpoint is defined before scoring, assay/timepoint compatibility is justified, and all preprocessing/model selection are locked before the holdout is scored.

### Response
- GSE325315 is a plasma cfRNA track. Cohort 3 is a same-institution holdout, already examined once. Do not tune against it or rename it multi-site external validation.
- GSE267097 is a PBMC/single-cell-derived feature track. Its current 52-patient leave-one-patient-out result is internal research evidence.
- GSE273170 is a separate 50-patient axi-cel LBCL PBMC/CITE-seq/scTCR study with GEO sample-level files and dbGaP-controlled raw sequence data. It is an independent PBMC research candidate relative to GSE267097, but sample/outcome mapping and cross-study patient overlap have not been independently ruled out. It is not a cfRNA validator. The current intake job audits metadata/archive only and does not train a model.
- The actual GSE273170 GEO intake contains 81 GSM records but only 10 unique public CAR aliases, versus 50 patients reported by the paper. This unresolved 40-patient discrepancy is a hard blocker; do not score, train, or call the available GEO subset a complete 50-patient external cohort. The large supplementary archive is not downloaded by CI while this patient-level blocker remains unresolved; its status is explicitly recorded as NOT_DOWNLOADED.
- GSE290722 is a separate longitudinal PBMC scRNA/scTCR response cohort: 32 enrolled, 29 outcome-consenting patients, published groups LtR=13, R=8 (relapsed), NR=8. The author per-cell metadata lacks a participant_id field. Patient mapping requires an exact `Cell.id` join to baseline Leukapheresis RNA sample headers, with patient aliases derived from the GEO GSM filenames; only those baseline-matched cells may enter a pre-infusion feature-transfer analysis. R means relapsed, not responder. It is not cfRNA. The new intake does not train a model; patient overlap and feature/cell-type harmonisation with GSE267097 remain to be checked.
- Any PBMC transfer evaluation requires a prespecified common feature contract, harmonized cell definitions, outcome/timepoint mapping, and patient-level overlap check. If those conditions cannot be met, report a signature-reproducibility analysis rather than predictive validation.

### Toxicity
- CRS, ICANS and ICAHT are separate endpoints with their own time origin, grading definition, comparator group, assay and sampling window.
- Do not train a predictor from case-enriched mechanistic cohorts or severe class imbalance.
- JCI207142-WRS is post-infusion monitoring, not a pre-infusion predictor.
- GSE200296 (40 CRS / 3 no-CRS) is exploratory only.
- GSE269379 is ICANS-enriched and its non-CAR-T neurological controls are not CAR-T no-ICANS controls.
- GSE216005 requires patient/timepoint/grade/product attribution before any outcome modeling.
- GSE250444 provides an ex-vivo HSPC differentiation experiment (two cell-culture sample profiles), not 48 patient-level expression profiles; its clinical cytopenia cohort and scRNA experiment must not be conflated.
- A clinical cohort publication without a public patient-level data file is a data-access candidate, not an available validation set.

### Model metric report

For every predictive model track, the final report must include:
- cohort diagram and independent sample counts;
- exact endpoint, event definition, time origin and prediction horizon;
- ROC-AUC and PR-AUC with confidence intervals;
- sensitivity, specificity and balanced accuracy at a frozen threshold;
- Brier score and calibration slope/intercept;
- subgroup and missingness analyses where sample size permits;
- patient-level overlap result (without disclosing identities);
- data, code, environment, preprocessing and model hashes;
- explicit failure reasons and non-promotion status.

Numeric biological acceptance thresholds must be justified and frozen before an independent cohort is opened. Do not derive a threshold from the already inspected GSE325315 Cohort-3 results.

## 4. Security and operational gate

Current use remains limited to public/de-identified research data and synthetic identifiers. Before any PHI-bearing staging or production use:
- field/object encryption at rest must be implemented and migration-tested;
- key management must support separation of duties, versioning, rotation, backup and recovery;
- TLS ingress, database/object-store/backup encryption and managed secrets must be verified in the target environment;
- audit events must be protected against unauthorized change and have retention/access review policies;
- independent authenticated penetration testing, threat-model review and incident-response exercise must be completed;
- data retention/deletion, backup restoration and access revocation must be tested.

These are blockers for live-PHI/production operation and must not be bypassed to claim TRL 5. The research-only demonstrator uses no live PHI.

## 5. Research-user evaluation

Minimum relevant-environment demonstration:
- at least three research users (bioinformatics/research scientist/operator roles);
- at least two independent sessions on the frozen build;
- tasks: create project, inspect cohort provenance, run or retrieve a permitted analysis, inspect aggregate report, export evidence bundle, and trace an audit event;
- record task completion, time, user errors, blocked unsafe actions and qualitative feedback;
- no critical workflow blocker and all known errors assigned to a severity/owner.

This is a usability/engineering demonstration, not clinical utility evidence.

## 6. Decision rule

TRL 5 is accepted only when all mandatory gates are either passed with artifacts or explicitly excluded from the frozen intended use with a documented rationale. A gate cannot be passed by changing its threshold after observing results, by relabeling synthetic data as real, by pooling incompatible modalities, or by claiming sample-level identifiers prove patient-level independence.

The current state remains **TRL 4** until the independent response evidence, toxicity data access, relevant-environment research-user demonstration, and security/operational review are complete.

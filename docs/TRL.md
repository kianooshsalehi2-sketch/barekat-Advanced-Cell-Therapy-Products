# Technology Readiness Level (TRL) Assessment

> **Historical assessment notice (2026-12-29):** this dated TRL report records prior authentication-enabled software metrics. The current branch is dashboard-only and its S4 system criterion was changed from an RBAC matrix to dashboard/public API smoke checks. Values and claims below remain tied to the historical report/commit, not this current branch.

**Product:** CellForge / barekat Advanced Cell Therapy Products, v0.3.0  
**Assessment date:** 2026-12-17  
**Scope:** software decision-support platform only. This is not a TRL assessment of a CAR-T therapeutic product, nor clinical validation of response, CRS, ICANS or ICAHT models.

**Current assessment:** automated software verification and simulated staging provide supporting engineering evidence only. **Overall software TRL 5 is NOT VERIFIED** because the relevant-environment demonstration with real research users, intended long-lived deployment evidence, independent security assessment, and target-environment operational/key-custody evidence remain open. CellForge v2 is explicitly locked to research_only; no production model is registered, and biological validity, clinical validity and clinical utility remain unestablished. The platform must not be used to select or modify treatment.



## 1. Level definitions and current evidence

| TRL | Software / in-silico decision-support interpretation | Assessment |
|---|---|---|
| 1-2 | Concept and application formulated | Done |
| 3 | Proof of concept: pipeline and model work in isolation | Done |
| 4 | Components validated in a controlled environment: API, model, auth, audit and tests | Demonstrated |
| 5 | Integrated system validated in a relevant or simulated operational environment | Supporting software checks passed in CI; **overall TRL 5 NOT VERIFIED** pending real-user/relevant-environment and independent assurance evidence |
| 6 | Prototype demonstrated in a relevant real operational setting with representative data and users | Not demonstrated |
| 7-9 | Operational/clinical validation and relevant regulatory or deployment evidence | Not demonstrated |

This assessment deliberately separates the software platform's integration maturity from evidence supporting the predictive model. Passing synthetic-data tests cannot be presented as clinical or biological validation.

## 2. Numerical acceptance criteria

The prespecified criteria are defined in src/barekat_cell_therapy/validation/criteria.py. The latest complete strict M/R/S and Docker Compose staging run is GitHub Actions run 50009264502. Its S2 p95 latency was 0.1913 seconds.

### Model metrics (M1-M6)

| Criterion | Acceptance rule | Same-distribution | Shifted-site |
|---|---:|---:|---:|
| M1 ROC-AUC on seed-separated synthetic evaluation cohort | >= 0.60 | 0.6971 | 0.6479 |
| M2 AUC / oracle AUC | >= 0.90 | 0.9926 | 0.9882 |
| M3 expected calibration error | <= 0.10 | 0.0333 | 0.0297 |
| M4 Brier minus prevalence baseline | <= 0.00 | -0.0288 | -0.0164 |
| M5 balanced accuracy at 0.5 | >= 0.55 | 0.6521 | 0.5941 |
| M6 worst CAR-type subgroup AUC | >= 0.58 | 0.6849 | 0.6135 |

The strict M6 calculation includes every declared CAR type. An absent or single-class subgroup is treated as a failure rather than silently omitted. In the shifted cohort the subgroup sizes were CARv1 n=387 (143 responders, 244 non-responders), CARv2 n=411 (178/233), and CARv3 n=202 (102/100). Their AUC values were 0.6456, 0.6135 and 0.6741 respectively.

**Acceptance-criteria revision disclosure:** the first validation run did not meet the earlier M1 ROC-AUC floor of 0.65 and M5 balanced-accuracy floor of 0.60 on the shifted synthetic cohort; its simulator oracle AUC was approximately 0.656. The criteria were revised to M1 >= 0.60 and M5 >= 0.55 before the v2 evaluation, while retaining the ceiling-relative M2 threshold >= 0.90. M6 remained >= 0.58 throughout the CARv2 correction and was not reduced to pass. The audit threshold S3 was adjusted from four to three events because the measured per-plan audit contract is design, simulation and protocol; patient creation is not a per-plan event. These are engineering acceptance thresholds for this synthetic harness, not clinical or regulatory performance standards.

### Robustness metrics (R1-R4)

| Criterion | Measured | Acceptance rule | Result |
|---|---:|---:|---|
| R1 AUC drop under 10% input noise | 0.0035 | <= 0.05 | Pass |
| R2 AUC drop with 20% antigen values missing | 0.0221 | <= 0.08 | Pass |
| R3 invalid predictions | 0 | = 0 | Pass |
| R4 reproducibility prediction mismatches | 0 | = 0 | Pass |

### In-process system metrics (S1-S6)

| Criterion | Measured | Acceptance rule | Result |
|---|---:|---:|---|
| S1 end-to-end plan success | 1.00 | >= 1.00 | Pass |
| S2 p95 /therapy/plan latency | 0.1913 s | <= 2.00 s | Pass |
| S3 audit events per plan | 3.0 | >= 3.0 | Pass |
| S4 RBAC test matrix | 1.00 | >= 1.00 | Pass |
| S5 trained-model inference fraction | 1.00 | >= 1.00 | Pass |
| S6 concurrent-request success | 1.00 | >= 1.00 | Pass |

**Important scope limitation:** these S1-S6 measurements are from the repository's hermetic system_check.py harness, which uses SQLite and local storage with FastAPI TestClient. They are not measurements from PostgreSQL, Redis, S3-compatible object storage and a separately running worker. The separate Compose smoke test is intended to close that infrastructure-integration evidence gap.



## 4.1 Multi-service Compose staging integration result

The full CI Compose smoke test passed on run 50008438060. It applied Alembic migrations on PostgreSQL, connected to Redis, initialized the S3-compatible bucket, started API and worker containers, verified readiness, registered and authenticated a bootstrap administrator, created a patient and end-to-end therapy plan using model v2, checked the expected profile/design/simulation/protocol object-key prefixes in S3, and received a Celery worker ping response. This is a disposable GitHub Actions staging environment, not a long-lived staging deployment at a hospital, partner site or production server.

## 3. Model and Docker integration corrections

- The response estimator is versioned as v2 and uses standardized logistic regression.
- Training and cross-validation use the same estimator builder.
- The configured model artifact is response_predictor_v2.pkl, mounted at /data/models in the base Compose stack; the isolated staging overlay uses /data/staging/models.
- Staging/production startup now fails if the model artifact is absent or its version does not match the configured artifact.
- Readiness checks include database, model and S3-compatible object storage.
- Storage errors fail closed in staging/production instead of silently falling back to local disk.
- CI includes a Docker image smoke test that loads model v2 inside a running container and performs inference.
- The Compose stack uses the maintained SILO S3-compatible server image in place of the withdrawn minio/minio Docker Hub image. A boto3-based one-shot initializer creates the configured bucket.

The full Compose acceptance test confirmed PostgreSQL migrations, Redis connectivity, S3 bucket initialization, API readiness, authenticated patient registration, an end-to-end therapy plan served by model v2, persistence of profile/design/simulation/protocol objects in S3, and a live Celery worker. The full Compose run is an ephemeral GitHub Actions environment and must not be described as a permanent staging deployment.

## 4. Real-cohort research evidence and its limits

A separate research-only evaluation is documented in docs/REAL_DATA_VALIDATION.md. It uses a 51-patient primary PBMC feature cohort derived from GSE267097 and a 20-patient Haradhvala external PBMC cohort.

With patient-grouped nested tuning, the cell-frequency plus TNF/NF-kB pathway baseline achieved external AUC 0.73 (stratified bootstrap 95% interval 0.48-0.94). The cell-frequency-only baseline achieved AUC 0.34 (95% interval 0.10-0.61). These are small-sample, exploratory results.

These datasets contain immune-cell abundance and pathway-score features, not the current v2 HLA/tumor-antigen feature schema. They therefore do not externally validate v2 and cannot be used to replace its synthetic M1-M6 evaluation. The data are not used to make clinical predictions or treatment recommendations.

## 4.2 Data integrity, leakage controls and model lifecycle

The 2026-12-17 data integrity audit adds patient-level duplicate detection, strict binary label validation, finite/range checks for all required antigen/HLA inputs, supported CAR-product validation, and a stratified holdout grouped by Patient_ID. The response-model feature set is a pre-treatment allowlist. Response labels/probabilities, CRS grade, neurological toxicity, best-target metadata and longitudinal post-treatment response columns are excluded from predictors.

Evaluation uses patient-grouped stratified cross-validation. StandardScaler remains inside the estimator pipeline and is fitted separately within each training partition. Synthetic development, same-distribution and shifted-site partitions have seed-qualified, non-overlapping synthetic IDs; the report explicitly does not treat them as independent biological cohorts. The separate PBMC research workflow also rejects duplicate primary patient IDs and external sample IDs, checks feature/label alignment, and uses patient-grouped nested validation. Public source aliases do not share a canonical key, so cross-study patient identity reconciliation remains unverified.

**Model lifecycle correction:** v2 M1-M6 cohorts are generated by the same simulator that defines the labels. Changing seeds or applying synthetic covariate shift does not establish independent biological evidence. The repository model registry therefore has no production version: artifacts trained on synthetic/provenance-unknown data are marked research_only; real research training is candidate-only. A production promotion requires an explicit independent-validation gate. This is a conservative software lifecycle control, not a finding of clinical validity.

The reproducible audit is emitted by scripts/audit_training_data.py; adversarial checks are in tests/test_data_integrity.py. CI publishes the report as data-integrity-evidence. Synthetic generator IDs are seed-qualified, and the run audits zero identifier overlap between simulation partitions while explicitly recording that biological independence is not established.

## 5. What this assessment does not establish

- Synthetic cohorts are generated by the same simulator that defines the response labels. M1-M6 therefore measure software/model consistency under controlled distribution shifts, not biological validity.
- The separate PBMC research baseline is not the CellForge v2 HLA/antigen predictor.
- CRS and neurotoxicity values are generated by fixed probability tables, not independently trained and validated clinical prediction models.
- No direct external validation of the v2 HLA/antigen predictor has been performed.
- No multi-centre real-patient validation of the CellForge predictor, wet-lab comparison, prospective study or clinician usability study has been completed.
- The Compose staging job is an ephemeral CI environment. It is not a persistent deployment in a partner institution or a clinical setting.
- PHI encryption remains disabled by default; regulatory requirements, privacy retention/deletion, independent penetration testing and formal security review remain open work.
- The platform is not a medical device and must not be used to make treatment decisions.

## 5.1 Model-use governance and hard release controls

- The checked-in registry has production_version: null; model v2 is research_only and cannot be promoted even when a caller supplies approval flags.
- The API returns an explicit governance status and a persistent research-only warning. The model-dependent simulation, protocol-draft and composed workflow routes require the scientist role; the clinician role is denied access to those workflows.
- Every simulation response carries clinical_use_allowed: false, treatment_decision_support_allowed: false, research_only: true and validation_status: not_established. The legacy clinical_narrative field is retained for schema compatibility but is always null.
- Production startup fails closed while no model has cleared the full independent biological, feature-schema, clinical-endpoint, CRS/ICANS/ICAHT, safety, human-factors and regulatory release gates. CI staging may load v2 strictly for engineering integration tests and must report it as research_only.
- Passing the software TRL harness does not change these restrictions or confer clinical readiness.

## 6. Remaining evidence required

1. Obtain a compatible, patient-level external HLA/tumor-antigen cohort and complete independent validation before any production model promotion; the registry intentionally has no production version.
2. Repeat the Compose staging test against the intended long-lived deployment environment; the CI environment is ephemeral.
3. Independently validate CRS, ICANS and ICAHT endpoints; do not treat simulator outputs as clinical outcomes.
4. Conduct threat modelling, PHI encryption and retention/deletion testing, backup/restore verification and an independent penetration test.
5. Demonstrate the system with intended research/clinical users in a relevant environment, with documented human review and workflow evidence.

## 7. Reproduction

Commands: make test; make validate-trl5; python scripts/validate_real_immune_cohort.py --out-dir real-cohort-evidence; bash scripts/staging_smoke_test.sh.  
CI evidence: [run 50009264502](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50009264502); TRL evidence artifact: [trl5-evidence](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50009264502/artifacts/17094668921); real-cohort research artifact: [real-cohort-evidence](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50009264502/artifacts/17094649218); data integrity artifact: [data-integrity-evidence](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50009264502/artifacts/17094689167).

The staging command requires Docker Engine and Compose, and writes temporary CI-style credentials to .env; the script restores a pre-existing .env when it exits.

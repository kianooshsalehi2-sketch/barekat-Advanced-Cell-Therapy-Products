# CellForge TRL 5 — Master Execution Plan

> **Baseline-plan notice (2026-12-29):** this dated plan was authored for an earlier authentication-enabled codebase. The current dashboard-only branch intentionally removes account/login/RBAC until pilot needs are established. Account-flow tasks in this historical plan are not implemented or accepted in this iteration; use the current dashboard-only API docs and security assessment scope.

**Product:** CellForge (CAR-T research design and simulation software)  
**Assessment target:** TRL 5 for the integrated research-software prototype in a relevant CAR-T research environment.  
**Plan created:** 2026-12-17  
**Baseline branch:** `security/stage-9-hardening`  
**Baseline commit:** `d5185c997875d6d400bc8343041344d34acc7dcc`  
**Plan status:** Execution order fixed; individual gates remain open until evidence is attached.

---

## 1. Target and scope lock

The target claim is:

> CellForge is an integrated research-software prototype whose principal workflow has been validated in a relevant CAR-T research environment using representative, traceable inputs, reproducible tests, and documented user evaluation.

This is **not** a claim that CellForge is a certified medical device, has clinical utility, or can guide diagnosis, patient risk classification, treatment selection, CAR construct selection, dose selection, or CRS/ICANS/ICAHT management.

The current response model v2 and toxicity outputs remain `research_only` unless and until the corresponding scientific validation gates are independently met. A successful software TRL test does not promote a model to clinical use.

Two evidence lanes must remain separate:

1. **Software TRL 5 lane:** integrated workflow, representative research inputs, relevant research environment, reproducible operation, documented limitations and user demonstration.
2. **Scientific predictive-validity lane:** assay-compatible patient-level data, independent validation, endpoint-specific evaluation, sufficient sample size and uncertainty analysis. This lane is required for predictive-performance claims about a particular model, but must not be conflated with generic software TRL.

## 2. Execution rules

- Work only on `security/stage-9-hardening` until a reviewed pull request is ready. Do not merge to `main` without explicit approval.
- Execute gates in numeric order. Do not mark a gate passed because a document or test script exists; require completed execution evidence.
- Every result must identify commit SHA, workflow/run ID, dataset accession/source, exact inputs, software/model version, timestamp, output artifact and SHA-256 where applicable.
- Never combine cohorts merely because they are CAR-T-related. Preserve assay, indication, product, timepoint, label definition and patient identity.
- Do not infer HLA genotype from RNA expression, surface antigen density from an uncalibrated transcript count, or missing clinical outcomes from plots.
- Keep PHI and direct identifiers out of GitHub, CI artifacts and public reports.
- If an access-controlled dataset, research institution, external participant, or independent tester is needed, prepare the protocol and request package; do not claim access, consent, review or testing until it actually happens.
- A failed acceptance criterion blocks transition to the next gate. Repair, rerun and record the result.

## 3. Fixed priority and gate sequence

### Gate 0 — Baseline, scope and evidence control

**Purpose:** establish one reliable technical baseline and eliminate contradictory maturity claims.

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G0.1 | Freeze scope as CAR-T research software; explicitly exclude clinical-use claims | Governance document and API guardrails exist | Scope is consistent in README, dashboard, API, model registry and TRL report |
| G0.2 | Pin baseline branch and commit; keep main untouched | Branch head verified at `d5185c9...`; branch is ahead of main | All new work references this branch and commit ancestry |
| G0.3 | Consolidate known findings and prior evidence | Stage 11–13 documents exist | Single report links current-head artifacts and marks stale evidence |
| G0.4 | Define test/evidence naming and gate rules | Partly present | Every later task has traceable evidence and explicit pass/fail status |

**Gate 0 exit:** scope and evidence baseline are internally consistent. Existing CI results are retained as baseline evidence, not rerun without a code/configuration change.

### Gate 1 — Data discovery, rights and acquisition

**Purpose:** establish what real evidence is actually available, legally usable and compatible with the intended model.

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G1.1 | Audit all 14 catalogued studies and add any newly identified candidates | Candidate catalog exists; several records are metadata-only or outdated | Candidate matrix includes accession, assay, indication, product, timepoint, outcomes, sample count, site, access route and caveats |
| G1.2 | Identify feature-compatible data for v2 HLA/tumor-antigen inputs | **Open critical gap** | Patient-level pre-treatment HLA and tumor-antigen measurements, CAR/product metadata and response labels are mapped in the same cohort |
| G1.3 | Pursue controlled-access clinical data route | Not acquired | A legitimate research proposal/access path is documented; no assumption of automatic registry access |
| G1.4 | Separate alternative assay-compatible research tracks | GSE267097/Haradhvala and GSE325315 candidates identified | PBMC, cfRNA, tumor RNA, NanoString, HLA typing and protein assays remain distinct datasets and models |
| G1.5 | Verify rights, consent, access conditions and redistribution limits | Rights review remains open for some author-derived CSVs | Per-source rights status is documented; prohibited data are not redistributed |
| G1.6 | Download eligible public data reproducibly | Existing runtime download pipeline passes for the PBMC baseline; other studies are catalogued but not all staged | Files, source URLs, accession, byte counts, SHA-256, retrieval date and schema checks are recorded |
| G1.7 | Reconcile samples, patients, repeats, labels and cohorts | Partial; cross-study canonical identity not established | Patient-level mapping is audited; duplicates/repeats and unknown labels are handled explicitly |
| G1.8 | Freeze a versioned dataset manifest | Manifest exists but current-head synchronization is required | Manifest matches the latest validated download and evidence run |

**Dataset-selection constraints:**
- GSE267097 and GSE197268 are useful for a PBMC feature baseline, not direct v2 HLA/antigen validation.
- GSE325315 (91-patient cfRNA study) is a strong candidate for a separate cfRNA response research track; its locked Cohort 3 is a within-study holdout, not multi-site external validation for v2.
- GSE200296 has severe CRS class imbalance (40 CRS vs 3 no-CRS in the catalogued source) and is exploratory, not a stand-alone CRS classifier dataset.
- GSE269379 is mechanistic ICANS material without an adequate CAR-T-treated no-ICANS control group.
- GSE216005 is currently mechanistic/metadata-limited for ICAHT; endpoint and patient-level mapping are not complete.
- JCI207142-WRS is a 41-patient, three-centre post-infusion biomarker candidate (CRS/ICANS); it is not a pre-infusion predictor and requires individual-level supplement extraction and audit.
- GSE248835, GSE153437/GSE153438 and GSE153670 may support narrowly defined tumor-expression/signature research, but they are not interchangeable with HLA genotype, surface antigen density or plasma cfRNA.
- Registry sources such as EBMT require a formal research pathway, eligibility, governance, consent and access approval. They are not open-download datasets.

### Additional candidate leads found during this plan setup

These candidates are added to the Gate 1 screening queue, not accepted as compatible validation cohorts:

- **GSE273170:** approximately 50 LBCL patients treated with axi-cel, with serial peripheral-blood single-cell RNA/TCR data and complementary immune profiling. Evaluate for a separate baseline immune-state/response research workflow. It does not directly provide the complete HLA genotype + tumor-antigen feature schema used by v2.
- **GSE298011 / GSE298012:** 39-patient real-world anti-BCMA CAR-T multiple-myeloma biomonitoring datasets (bulk RNA-seq and single-cell RNA-seq). Evaluate for a separate BCMA-product research track; do not pool with CD19 LBCL cohorts or treat as direct v2 validation.
- **2026 tumor-CD19 expression study:** public supplementary WES/RNA-seq resources include sample-level CD19 alteration/expression data across a larger LBCL population. Assess exact patient/outcome crosswalk, assay definition and reuse rights. RNA expression is not automatically equivalent to calibrated surface antigen density or HLA genotype.
- **EBMT Registry:** controlled clinical-data access route to investigate through a formal research proposal/working-party route. Patient-level sharing is conditional on governance, applicable consent and approvals; registry access must not be assumed.

### P0-01 execution record (2026-12-17)

- The exact current v2 feature contract was audited: eight antigen percentage fields, two HLA dosage fields, a generic CAR category and simulator-derived interaction features.
- No public cohort was identified that supplies all these fields as a coherent patient-level, pre-treatment, product-mapped and outcome-linked dataset.
- Scientific design review identified a specific concern: conventional surface-antigen CAR recognition is generally MHC/HLA-independent. The current generic positive HLA response boost needs mechanistic justification or a new versioned feature schema; it must not be presented as an established biomarker.
- GSE325315 was selected for an independently versioned **cfRNA research baseline**, not for v2. A validator, locked Cohort-3 design, Cohort-2 pre-lymphodepletion sensitivity analysis, offline tests and CI evidence job are implemented:
  - `scripts/validate_gse325315_cfrna_candidate.py`
  - `tests/test_gse325315_research_baseline.py`
  - CI job: `GSE325315 cfRNA research baseline (separate from v2)`
- The version-aware evaluation passed in CI run `50064642711`, on evaluated product commit `c94d8978c0b3c935892b4a2599957dac1579cd83`; the cfRNA job completed successfully.
- Dataset integrity: 91 sample records, 60,708 gene rows, exact sample-set match, finite nonnegative integer counts and expected cohort labels/timepoints. Raw-count SHA-256: `7e2e0f336dbdb6cc4571444d179e6e67a6ff2b1880b73e7a4b4233a0e1b9b26a`.
- Current best locked Cohort-3 result: LN signature, Cohorts 1+2 → 3, AUC 0.768; stratified bootstrap 95% CI 0.544–0.952; sensitivity 0.92; specificity 0.70; balanced accuracy 0.81; Brier 0.1608 vs train-prevalence baseline 0.2044. Cohort-2-only sensitivity analysis: AUC 0.748 (95% CI 0.516–0.952). Holdout n=35; uncertainty remains wide.
- Current evidence artifact: [GSE325315 artifact 17121263110](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50064642711/artifacts/17121263110), ZIP SHA-256 `2061aa030e4203bb23ef24c52d416f702b687c2e17f4c7884b83dd1010852a6c`.
- These results are for a separate cfRNA signature, not v2 validation and not multicentre external validation. Brier and sample-size limitations remain material; no clinical-use claim is permitted.
- Aggregate evidence and source hashes are in `data/real/GSE325315/research_baseline_summary.json`. Raw patient-level matrices are runtime-only and are not committed.
- The fallback's research-evaluation CI gate is complete, but formal source data-rights review remains open before broader redistribution/reuse. Direct v2 compatibility remains open.
- Data compatibility and access routes are recorded in `data/real/p001_feature_compatibility.json` and `docs/P0_01_FEATURE_COMPATIBILITY_AND_DATA_PLAN.md`.
- Controlled-access request package prepared in `docs/P0_01_CONTROLLED_DATA_ACCESS_REQUEST_PACKAGE.md` for the CD19 quantitative cohort, Kite 580/203 multi-trial cohort and EBMT registry route. No external request has been sent and no patient-level access is claimed.

**Gate 1 exit:** at least one fully rights-reviewed, reproducibly retrievable real dataset is selected for the stated research workflow; each intended model has an explicit compatible feature/endpoint map. If no compatible patient-level v2 cohort is available, v2 stays research-only and a separate model/workflow is designed around the assay that is actually available. No synthetic conversion of incompatible features is permitted. For P0-01 specifically, the separate GSE325315 cfRNA pipeline is an implemented and CI-validated fallback; source-data rights review and direct v2 compatibility remain open pending source terms, compatible patient-level data and scientific schema review.

### Gate 2 — Model and scientific evidence

**Purpose:** ensure that CellForge does not imply a predictive capability unsupported by its data.

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G2.1 | Define intended-use statement and target label for every model | Partly documented | Response, CRS, ICANS and ICAHT each have separate target population, timepoint, label definition and excluded use |
| G2.2 | Reconcile model input schema to selected real assay | Open for v2 | Every feature has source definition, units, timing, missingness and transformation |
| G2.3 | Freeze analysis plan before model evaluation | Synthetic criteria exist; real-data plan needs model-specific preregistration | Cohort split, endpoints, metrics, subgroups and thresholds are fixed before holdout evaluation |
| G2.4 | Build reproducible training/evaluation pipeline | PBMC pipeline exists; v2 real-compatible route open | Patient-grouped split, fold-local preprocessing, no leakage, reproducible seeds and provenance |
| G2.5 | Evaluate simple baselines and candidate model | PBMC baseline has exploratory results; v2 has synthetic-only metrics | Report AUC, calibration, Brier, sensitivity, specificity, balanced accuracy, confidence intervals and baseline comparison |
| G2.6 | Keep independent cohort locked | Partial for selected research baselines | No tuning or feature selection using external holdout outcomes |
| G2.7 | Report subgroup and uncertainty limitations | Synthetic subgroup evidence exists; real cohort small | No absent/single-class group silently omitted; uncertainty and class imbalance visible |
| G2.8 | Decide response model status | v2 currently research-only | Registry status matches actual evidence; production_version remains null until release requirements are met |
| G2.9 | Review CRS model/output | Fixed probability-table simulation, not validated predictor | Either keep visibly simulation-only and exclude predictive claim, or implement a separate evidence-backed model after adequate data |
| G2.10 | Review ICANS model/output | Fixed probability-table simulation, not validated predictor | Same rule; mechanistic-only data cannot be presented as event prediction |
| G2.11 | Review ICAHT model/output | No valid independent predictive evidence | Same rule; keep simulation-only until a patient-level endpoint cohort is adequate |
| G2.12 | Update dashboard/API labels and warnings | Persistent research-only guardrails exist | UI and API never overstate model validity; source, model version and uncertainty are visible |

**Gate 2 exit:** the research workflow produces a reproducible result with an honest evidence boundary. Any unsupported prediction is disabled or labelled simulation-only. This gate does not authorize clinical use.

### Gate 3 — Integrated prototype in relevant research environment

**Purpose:** validate the whole software workflow in conditions representative of the intended CAR-T research setting.

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G3.1 | Maintain reproducible Compose stack | Full CI Compose smoke passed on baseline head | Clean build, migrations, PostgreSQL, Redis, object storage, API and worker all pass |
| G3.2 | Validate complete End-to-End workflow | Automated workflow passed | Authentication → input validation → analysis/design → simulation → protocol/report → persistence/audit completes |
| G3.3 | Connect workflow to the selected representative research dataset | Open | Data ingestion and outputs are traceable to real source records without changing the model schema dishonestly |
| G3.4 | Validate failure handling and recovery | API/DB/worker restart probes exist | Repeated restart, bounded retry, readiness, persistence and recovery evidence pass |
| G3.5 | Validate performance and concurrency | CI system thresholds exist | Load profile, p95/p99 latency, concurrency, memory/CPU and failure rates documented against a defined target |
| G3.6 | Validate backup/restore | Not established by restart test | Encrypted backup restore of DB, object storage, keys and configuration passes in isolated environment |
| G3.7 | Validate deployment configuration | CI Compose only | Documented target-like staging configuration, secrets, TLS boundary, network/access controls and operational owner |
| G3.8 | Validate encryption configuration and key lifecycle | AES-GCM code/tests exist; external KMS/HSM not connected | Staging uses injected non-default keys; migrations, key rotation and recoverability verified |

**Gate 3 exit:** the integrated prototype works reproducibly in a relevant research environment, not merely in a unit-test harness. Any unavailable partner infrastructure must be recorded as an external dependency, not assumed complete.

### Gate 4 — Research-user demonstration

**Purpose:** gather real evidence that intended users can operate and interpret the research workflow.

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G4.1 | Prepare synthetic-data-only demo workspace | Protocol and scenario prepared | Clean, isolated environment and synthetic data confirmed |
| G4.2 | Recruit independent research users | Not done | At least two users outside development team, with relevant research/informatics experience |
| G4.3 | Run supervised walkthroughs | Not done | Tasks are attempted without coaching; no PHI or identifiable patient records are entered |
| G4.4 | Record observations and feedback | Template prepared | Task completion, time, assistance, errors, clarity and limitation understanding captured |
| G4.5 | Resolve critical/high usability issues | Not done | Findings triaged, fixes committed and affected tasks retested |
| G4.6 | Produce signed/sanitized demo record | Not done | Session IDs, roles, commit, version, run IDs, evidence checksums and sign-off recorded |

**Gate 4 exit:** real sessions have occurred and the evidence package is complete. A written protocol alone is not a demonstration.

### Gate 5 — Independent security and operational assurance

**Purpose:** separate internal engineering checks from external assurance.

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G5.1 | Keep automated security suite green | Latest baseline security workflow passed | Bandit, dependency audit, secret scan and security regressions pass after every material change |
| G5.2 | Prepare independent penetration-test scope | Threat model exists | Scope, test accounts, rules of engagement, target environment and data restrictions approved |
| G5.3 | Obtain independent penetration test | Not performed | Qualified external tester completes scoped authenticated test and issues report |
| G5.4 | Remediate and retest findings | Not yet applicable | Critical/high findings closed or formally risk-accepted by accountable owner; retest evidence attached |
| G5.5 | Verify key custody and deployment privacy | External KMS/HSM and deployment controls remain open | Key storage/access/rotation/revocation, pseudonymization, retention/deletion and audit controls verified in target environment |
| G5.6 | Complete operational runbook | Partly documented | Monitoring, alerting, incident response, RPO/RTO, backup retention and recovery ownership tested |

**Gate 5 exit:** the intended research deployment has a documented and independently reviewed security posture. CI success alone is not the independent test.

### Gate 6 — TRL 5 close-out and controlled publication

| ID | Task | Current evidence/status | Acceptance condition |
|---|---|---|---|
| G6.1 | Reconcile all stage reports | Reports exist but some evidence pointers are stale | Stage 11–13 and master evidence report agree with current branch head |
| G6.2 | Build final evidence dossier | Open | Every TRL 5 criterion links to a concrete test, demo, data or environment artifact |
| G6.3 | Perform independent TRL review | Not done | Reviewer checks claim, environment relevance, evidence provenance and limitations |
| G6.4 | Decide maturity verdict | Not yet defensible | TRL 5 claimed only if all core software/relevant-environment gates pass |
| G6.5 | Prepare PR to main | Branch is not merged | PR includes summary, evidence links, risk notes and retest results; do not merge without approval |

## 4. External dependencies that cannot be fabricated

The following require a real external party or authorization and cannot honestly be marked complete by repository changes alone:

1. Access to restricted registry or hospital patient-level records, including required ethics/governance/consent approvals.
2. Actual participation of independent CAR-T researchers in the demo.
3. An independent third-party penetration test and its signed report.
4. Deployment-specific KMS/HSM, host/network controls and restore exercise on the target infrastructure.
5. Formal independent TRL review/sign-off, if the receiving funder or evaluator requires it.

The execution owner must prepare the request packages, technical documentation and test harnesses, but must not invent approvals, participants, access or external attestations.

## 5. Current verified baseline (not a completion claim)

At baseline commit `d5185c997875d6d400bc8343041344d34acc7dcc`:

- CI run `50056408277`: lint, unit tests, TRL software harness, Docker build/model inference/full staging Compose smoke test, real-cohort pipeline and data-integrity audit passed.
- Security run `50056408231`: security regression tests, dependency audit, secret-history scan and Bandit completed successfully.
- The full Compose job ran against an ephemeral CI stack; it is not a persistent deployment in a partner institution.
- The GSE267097/Haradhvala PBMC baseline is exploratory and does not validate v2's HLA/tumor-antigen schema.
- The response model v2 remains `research_only`; `production_version` is null.
- CRS/ICANS outputs remain fixed probability-table simulations; independent predictive validity for CRS, ICANS and ICAHT is not established.
- The human research-user session has not been conducted.
- Independent penetration testing, external KMS/HSM integration, and backup/restore in the target environment remain open.

## 6. Working status board

| Gate | State at plan creation | Next action |
|---|---|---|
| Gate 0 — Baseline/scope | Partially evidenced | Consolidate current-head evidence and scope labels |
| Gate 1 — Data | Partially complete; exact v2-compatible data and rights review open | Resolve compatible v2 data; separate cfRNA fallback is implemented and CI-validated |
| Gate 2 — Model evidence | Open | Lock schema/endpoint; preserve model governance |
| Gate 3 — Relevant environment | Partially evidenced | Connect representative data and establish target-like staging |
| Gate 4 — Research-user demo | Prepared, not executed | Recruit and run sessions |
| Gate 5 — Security/operations | Partially evidenced | Restore test, independent pentest and deployment key custody |
| Gate 6 — TRL close-out | Open | Final evidence dossier and review |

**Rule:** update this board after each gate, with commit SHA and evidence links. Never change a state to complete without the acceptance condition being satisfied.

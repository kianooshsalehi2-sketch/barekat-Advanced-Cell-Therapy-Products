# CellForge TRL-5 Gap Closure Register

**Baseline date:** 2026-12-18  
**Evidence update:** 2026-12-18; dataset pipeline run `50234520396`; crosswalk run `50233903447`.  
**Status:** Open — no TRL-5 claim until every required gate has source-backed evidence.

This register separates work that can be performed inside the repository from evidence that requires external data custodians, research users, partner sites, or independent assessors.

## Gate 1 — Model performance and M6

**Status: NOT MET / real-world predictive validity not demonstrated**

Verified software-harness result:
- Shifted-site synthetic worst CAR-type subgroup AUC: 0.5596.
- Pre-specified M6 threshold: ≥ 0.58.
- Result: fail. The threshold must not be reduced to force a pass.

Real-cohort baseline evidence:
- GSE325315 held-out Cohort 3: 35 patients, ROC AUC 0.488, balanced accuracy 0.470, Brier skill -0.957.
- GSE267097 held-out test: 8 patients (6 R / 2 NR), ROC AUC 0.667; this sample is too small for a reliable performance claim. Internal validation was ROC AUC 0.250 with negative Brier skill.

Required work:
1. Keep the synthetic M6 test as a software-regression test; perform an error analysis by CAR subgroup, sample count, prevalence, and feature distribution.
2. Freeze the intended prediction task: population, input timepoint, assay, CAR construct/product, outcome definition, horizon, and intended user.
3. Build and validate separate assay-specific candidates. Do not concatenate cfRNA, bulk RNA, and scRNA features as if they were measured on the same scale.
4. Pre-register model, features, preprocessing, endpoint, primary metric, subgroup analysis, and acceptance criteria before touching a final holdout.
5. Report confidence intervals, calibration, sensitivity/specificity, prevalence-aware baselines, missingness, and subgroup sample counts. Do not promote a candidate because one small test split has a favorable AUC.

**Closure evidence:** reproducible run ID, source manifest and hashes, frozen model hash, patient-level split manifest, endpoint mapping audit, full metrics and confidence intervals, independent review, and a documented go/no-go decision.  
**External dependency:** sufficiently sized independent real patient cohorts and scientific/statistical review.


### Reproducibility investigation — M6

The last CI run used an unconstrained dependency resolver. Its log records Python 3.12.16, NumPy 2.5.5, pandas 3.1.2, SciPy 1.18.1, scikit-learn 1.10.0 and joblib 1.6.0. A separate local reproduction with a different stack (including scikit-learn 1.8.0) reproduced the historical synthetic shifted-site M6 value of 0.5802, whereas the CI stack produced 0.5596. Because multiple numerical packages differ and the historical run's complete environment is not yet verified, this is a **dependency-drift hypothesis**, not proof that scikit-learn alone caused the difference.

Control added in this branch:
- Pin the TRL harness to the exact CI toolchain already observed (Python 3.12.16 and the five numerical/ML packages).
- Emit exact runtime package versions into each TRL evidence report.
- Keep M6 at ≥ 0.58. A passing result in a different environment will not override a failing result in the pinned environment; the frozen environment is for reproducibility, not threshold manipulation.

Next experiment: rerun on this pinned environment, inspect subgroup membership/sample counts and per-class score distributions, and investigate sensitivity to random seeds only as a pre-registered stability analysis. Do not choose a seed or dependency version solely because it produces a pass.


### Model architecture diagnostic — pinned environment

A diagnostic comparator was run on the same Python 3.12.16 / NumPy 2.5.5 / pandas 3.1.2 / SciPy 1.18.1 / scikit-learn 1.10.0 stack, using the same stratified 75% synthetic development split as the registered RandomForest model:

- Registered RandomForest on shifted-site synthetic scenario: overall AUC **0.6020**; worst subgroup CARv2 AUC **0.5596** (n=411; 178 responders, 233 non-responders) — M6 fails.
- StandardScaler + LogisticRegression diagnostic candidate: shifted-site overall AUC **0.6418**; worst subgroup CARv2 AUC **0.6064** — M6 passes in this synthetic diagnostic.
- Candidate shifted-site calibration/error metrics: ECE **0.0676**, Brier-minus-prevalence baseline **-0.0104**, balanced accuracy **0.5822**.
- At a fixed 0.5 threshold, candidate sensitivity was only **0.2719** and specificity **0.8925**. This operating point is not clinically acceptable by default and demonstrates why the current AUC/balanced-accuracy gates are insufficient to establish clinical utility.

The comparator remains `DIAGNOSTIC_ONLY_NOT_PROMOTED`. It must not be selected or deployed solely because it clears one synthetic threshold. The next comparison also records perturbation robustness and deterministic-repeat behavior. Any operating threshold must be specified with intended researchers before independent real-cohort evaluation.




### Updated real-cohort intake and preprocessing evidence — 2026-12-18

Verified GitHub Actions evidence:
- Intake/reconciliation: [run 50233903447](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50233903447); 10 default files downloaded, 0 download failures; reconciled sample mappings for GSE325315 (91/91), GSE267097 (57/57), and GSE248835 (256/256).
- Assay-specific preprocessing: [run 50234520396](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50234520396); overall status **PARTIAL**.
- GSE325315: 60,708 features, 91 patients; patient-level assignments 39 train / 17 internal validation / 35 study-reported Cohort 3 holdout. The held-out cohort is within the same study and is not multicenter proof.
- GSE248835: 817 normalized NanoString features; 128 labeled axi-cel patients; 89 train / 20 internal validation / 19 held-out test. The 122 SOC samples and 6 unclassified axi-cel samples are excluded from the axi-cel response target. Values are retained in author-normalized form. All splits are within one trial and exploratory only; no model was fitted.
- GSE267097: 57 patient outcome mappings are reconciled, but its approximately 2.3 GiB 10x RAW archive was not included in the lightweight PR run. Pseudobulk preprocessing therefore remains skipped; do not claim this assay is fully preprocessed.
- Source/processed hashes are recorded in `data/real/cohort_intake_manifest.json` and the run artifact. The GSE248835 crosswalk SHA-256 is `eb2d79aecb83b18cbd5f2387442eb9dc63939d8f40154bd0afac17aa867fd9e3`; its 128-patient normalized expression matrix SHA-256 is `3e68475904f8e8a9fcd69da094efdb2f6cc1f2a31ef2f09585ad7f703100d5f8`.

Interpretation: the ZUMA-7 cohort is now sample-reconciled and separately preprocessed, but it does not share the production predictor's HLA/CAR/antigen feature schema. It is a candidate for a separate, assay-specific model only; the 19-patient holdout is not an independent multicenter validation set.


## Additional cross-study PBMC research evidence — separate branch, separate model track

A research-only evaluation was executed on the separate branch `security/stage-9-hardening`, commit `c7f34fa9a75950962bf5bc963e4486f9a76ab545`, workflow run [50235597182](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50235597182), artifact [17198574945](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50235597182/artifacts/17198574945).

This was a separate PBMC immune-composition/pathway model trained on 51 GSE267097 patients and evaluated on 20 baseline Haradhvala/GSE197268 patients. Cell frequencies alone yielded external AUC 0.34 (95% CI 0.10–0.61); adding the CD16-monocyte TNFA/NFKB pathway feature yielded AUC 0.73 (95% CI 0.48–0.94), balanced accuracy 0.55, sensitivity 0.90 and specificity 0.20 at threshold 0.5. The external estimate is highly uncertain and the confidence interval includes 0.5. Hyperparameter and preprocessing fits were confined to the primary cohort, but canonical cross-study patient-identity reconciliation was not verified. The external sample is one study, not multicenter validation.

**Gate interpretation:** an actual cross-study real-data performance assessment exists for this orthogonal PBMC research track. It does not validate CellForge v2, does not close the independent multicenter gate, and does not establish clinical utility or validity. Full method, hashes, sample counts and limits are documented in `docs/validation/REAL_PBMC_CROSS_STUDY_EVIDENCE_2026-12-18.md`.

## Gate 2 — Demonstration in a relevant research environment

**Status: NOT DEMONSTRATED**

The current CI runs use synthetic fixtures, temporary SQLite, and local temporary storage. They are useful integration tests, but they are not a documented deployment in the target research environment.

Required work:
1. Define the target environment with a research partner: target workstation or staging server, network boundary, identity and access control, approved data source, storage/backup, model version, monitoring, and failure/recovery expectations.
2. Deploy a frozen release candidate without patient-identifiable data unless governance and approvals explicitly permit it.
3. Execute an end-to-end scenario: ingest approved de-identified cohort → QC/provenance checks → model run → interpretation/report → researcher review → audit export.
4. Record environment configuration, versioned data manifest, model/code/container hashes, test cases, measured latency, errors, recovery behavior, and deviations.
5. Obtain signed or attributable acceptance notes from the host research team.

**Closure evidence:** environment definition, deployment record, reproducible end-to-end execution logs, screenshots or session recordings where permitted, monitoring/audit export, issue log, and host-team sign-off.  
**External dependency:** a willing research partner and access to a representative research environment.

## Gate 3 — Evaluation by real researchers

**Status: NOT DEMONSTRATED**

No researcher evaluation or real-user session evidence is currently recorded in the repository.

Proposed evaluation protocol:
1. Recruit actual intended users (CAR-T researchers, computational biologists, or relevant clinical research staff) from the partner site. Record roles and relevant experience without collecting unnecessary personal information.
2. Give participants a fixed task script covering cohort selection, input/data-QC review, CAR design/simulation, interpretation of limitations, and export/audit review.
3. Observe task completion, critical errors, assistance required, time-on-task, misunderstood outputs, and workflow fit.
4. Collect structured usability ratings and qualitative feedback using a version-controlled instrument.
5. Log all findings against the exact product, model, data, and container versions. Fix critical usability or safety issues and repeat affected tasks.

**Closure evidence:** approved protocol/information sheet where required, participant role summary, task script, completed anonymized score sheets, observed task results, issue resolutions, and research-partner sign-off.  
**External dependency:** real participants, partner scheduling, and any ethics/privacy review required by the institution.

## Gate 4 — Independent multicenter validation

**Status: NOT COMPLETE**

The following public cohorts have been identified, but they are not yet a qualified multicenter validation set:
- GSE325315: pretreatment plasma cfRNA, 91 patients; Cohort 3 is a within-study held-out group, not proof of independent multicenter validation.
- GSE267097: pretreatment PBMC scRNA-seq, 57 treated patients; a distinct assay and study, requiring patient-level processing and endpoint checks.
- GSE273170: axi-cel LBCL study with 50 patients in the GEO summary and 58 consented subjects in dbGaP; raw data access is controlled. Baseline PBMC, post-infusion PBMC, and infusion product samples must not be mixed.
- GSE290722: longitudinal CAR-T dataset. Potential overlap with ZUMA-1-derived populations in other sources must be resolved before independence can be claimed.


Candidate pathways identified on 2026-12-18:
- **GSE248835 / ZUMA-7:** 256 baseline tumor biopsies (134 axi-cel, 122 standard-of-care) with a normalized NanoString PanCancer IO360/lymphoma-panel matrix. This is a strong public pretreatment tumor-expression candidate for a separate, axi-cel-specific response task, after GSM-to-outcome crosswalk and endpoint audit. The published reanalysis counts 58 sustained responses, 70 treatment failures and 6 unclassified cases in the axi-cel arm. This does not share the production model's exact feature space and must not be presented as validation of HLA/CAR/antigen predictions.
- **UC Health multicenter axi-cel cohort:** 416 real-world DLBCL patients across six UC academic health centers; the published early-relapse model analyzed 387 patients and reported OOS AUROC 0.82. Data are held in the institutional EHR warehouse, not publicly downloadable. Some UCLA patients may overlap another study. The model includes post-infusion labs, so it is relevant to a post-infusion relapse/safety module rather than pretreatment CAR design. The ICANS outcome is a structured-data proxy, not a fully ASTCT-adjudicated reference standard.

These are prioritized access and assay-specific validation routes; neither has yet been obtained or run by CellForge.

Required work:
1. Build a patient/sample-level overlap graph across source accessions, trial IDs, GSM/SRR accessions, patient pseudonyms, products, sites, and publication supplements.
2. Verify center/site provenance and define what makes each cohort independent.
3. Obtain data-use approvals and institutional permission where access is controlled; do not redistribute restricted patient-level material.
4. Harmonize only clinically compatible endpoints, baseline timepoints, treatment products, and assay features. Maintain separate assay-specific models where needed.
5. Run external validation with the model frozen before evaluation. Report site-wise and pooled performance, uncertainty, calibration, subgroup sizes, and failure analyses.

**Closure evidence:** signed data-governance decision, source/license register, deduplication report, site/center metadata, pre-registered analysis plan, frozen model hash, site-held-out results, and independent statistical/clinical review.  
**External dependency:** approved data access, site metadata, and collaboration with independent centers.

## Cross-cutting release controls

- The production predictor must remain separate from exploratory real-cohort candidates until an explicit, reviewed promotion decision.
- No threshold changes after looking at validation results.
- No post-hoc patient-level split, label inference, or feature leakage.
- Every input dataset requires a source URL, retrieval date, license/governance note, file hashes, patient/sample mapping, endpoint definition, assay/timepoint, and inclusion/exclusion record.
- Any clinical/PHI deployment additionally requires institutional security review, real key management, backup/recovery verification, and independent penetration testing. Automated DAST is not a substitute for an external security assessment.

## References

- NASA TRL definitions: https://esto.nasa.gov/trl/
- GSE325315: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315
- GSE267097: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE267097
- GSE273170: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE273170
- dbGaP phs002922.v2: https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/study.cgi?study_id=phs002922.v2.p1
- GSE290722: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE290722

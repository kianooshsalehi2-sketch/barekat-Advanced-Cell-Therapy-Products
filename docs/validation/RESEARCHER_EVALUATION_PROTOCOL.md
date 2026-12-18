# CellForge Researcher Evaluation Protocol

**Protocol version:** 1.0  
**Prepared:** 2026-12-18  
**Execution status:** NOT EXECUTED — NO PARTICIPANTS RECORDED  
**Evaluation type:** Workflow usability and research-fit evaluation, not clinical utility or treatment decision validation.

## 1. Objective

Determine whether intended CAR-T research users can correctly complete the documented CellForge research workflow, understand its data and model limitations, and produce a reproducible audit package without unsafe interpretation.

This evaluation cannot establish predictive validity, clinical benefit, medical-device performance or regulatory clearance.

## 2. Intended participants

Recruit actual intended users from a partner research group. Appropriate roles may include:
- CAR-T translational or cellular-therapy researcher.
- Computational biologist / bioinformatician who works with CAR-T cohorts.
- Clinical research scientist familiar with cohort endpoints and adverse-event definitions.

Record role and relevant experience only; avoid collecting unnecessary personal or sensitive information. The host institution decides whether ethics review, consent or other approvals are required. No participant should be asked to provide patient-identifiable data.

## 3. Frozen evaluation setup

Before recruitment or sessions, record:
- CellForge commit, frontend build, Docker image digest, model hash and dependency versions.
- Dataset and assay used, source manifest, checksums, endpoint definition and exclusions.
- Whether each displayed result is from real cohort QC, an exploratory research baseline, or synthetic simulation.
- User account role and permitted access.
- Task script and scoring sheet version.

A change to the UI, data, model or workflow that could affect task completion requires a new version identifier and may require repeating affected tasks.

## 4. Standard task script

Ask each participant to perform the tasks without coaching unless assistance is recorded:

| Task | Expected behavior | Critical error examples |
|---|---|---|
| 1. Identify dataset and assay | Find source, assay, population, timepoint and data-use notes | Treats cfRNA, scRNA-seq and NanoString as interchangeable |
| 2. Review data QC | Find checksum, missingness, sample counts and exclusions | Ignores failed QC or missing provenance |
| 3. Review endpoint and split | Identify endpoint labels and patient-level split boundaries | Uses unclassified cases as labels or overlooks patient leakage |
| 4. Run the supported workflow | Runs the correct assay-specific workflow or synthetic simulator | Feeds incompatible real features to the HLA/CAR/antigen model |
| 5. Interpret model output | States model version, evidence scope, uncertainty and limitations | Describes synthetic output as clinical prediction or a validated treatment recommendation |
| 6. Export reproducibility evidence | Exports commit, input hashes, settings, metrics and audit trail | Cannot reproduce or trace the run |

## 5. Measurements

Record for each task:
- Completion: completed / completed with assistance / not completed.
- Time-on-task.
- Errors, incorrect actions and recovery.
- Assistance required and points of confusion.
- Whether the participant correctly distinguishes real-cohort evidence from synthetic simulation.
- Whether the participant understands model scope, endpoint definition, uncertainty and non-clinical-use limitations.
- Participant-reported ease, confidence and workflow fit using a fixed questionnaire.

Use a validated usability instrument (for example, the System Usability Scale) only with its published wording and scoring method; retain the exact instrument version. Do not fabricate questionnaire scores or convert informal feedback into a formal score.

## 6. Critical safety/validity stop rules

Stop the session and log a critical issue if:
- A user can access data outside their assigned role.
- A dataset, endpoint or sample split is incorrectly represented.
- The application presents synthetic output as real clinical evidence.
- The UI implies treatment recommendation or patient-level clinical utility.
- A source, model or run cannot be traced to its declared version.
- Any participant accidentally enters PHI or other unauthorized data.

Resolve critical issues and repeat the affected tasks with the corrected build. Keep the failed session in the evidence log; do not delete unfavorable results.

## 7. Evidence retention

For every session retain, under the institution's approved access policy:
- Anonymous participant code, role and experience band.
- Date, facilitator and protocol version.
- Product/data/model/container versions.
- Task results, time, assistance, errors and deviations.
- Completed questionnaire using its fixed instrument.
- Participant comments, de-identified.
- Issue references and retest outcome.
- Consent/recording permission where required.
- Host research lead's review and acceptance or rejection.

Do not collect raw patient data, unnecessary participant identifiers, or recordings without permission.

## 8. Proposed session record template

| Field | Value |
|---|---|
| Participant code | NOT YET RECORDED |
| User role | NOT YET RECORDED |
| Protocol version | 1.0 |
| CellForge commit/build | NOT YET RECORDED |
| Dataset/assay | NOT YET RECORDED |
| Tasks completed | NOT YET RECORDED |
| Critical errors | NOT YET RECORDED |
| Assistance/time | NOT YET RECORDED |
| Questionnaire score | NOT YET RECORDED |
| Issues and retest | NOT YET RECORDED |
| Participant / host feedback | NOT YET RECORDED |

## 9. Completion decision

Mark this evaluation complete only after actual intended users have participated, all sessions and outcomes are recorded, critical issues are resolved and retested, and the host research lead has reviewed the evidence.

**Current determination:** protocol prepared; real researcher use and evaluation have not occurred.

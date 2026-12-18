# CellForge Relevant Research Environment Demonstration Protocol

**Protocol version:** 1.0  
**Prepared:** 2026-12-18  
**Execution status:** NOT EXECUTED IN A PARTNER RESEARCH ENVIRONMENT  
**Purpose:** Prepare a reproducible engineering demonstration for TRL assessment. This is not a clinical validation protocol.

## 1. Intended environment

The target is a research group's controlled workstation or institution-managed server where the intended users perform CAR-T translational or computational research. A developer laptop, GitHub-hosted CI runner, or temporary SQLite fixture is not accepted as the relevant environment.

Before execution, record:
- Institution/site, host environment, network boundary, operating system, CPU/RAM/GPU (if used), storage, and container runtime.
- Exact CellForge release commit, frontend build ID, Docker image digests, Python/runtime lock, model artifacts and SHA-256.
- Identity provider, named test accounts, role matrix, audit-log location, TLS termination, secrets/key management and backup policy.
- Approved data source, permitted purpose, de-identification status, data-use terms and institutional approval reference.
- Whether patient-level data are prohibited or allowed in the demonstration. Default is **no PHI**.

## 2. Scope control

The current real-data assets are separate assay-specific research datasets:
- GSE325315 — pretreatment plasma cfRNA.
- GSE267097 — pretreatment PBMC single-cell data; full 10x RAW preprocessing is not yet complete.
- GSE248835 — pretreatment tumor NanoString; 128 labeled axi-cel samples after crosswalk and exploratory preprocessing.

These feature spaces are not interchangeable. Do not concatenate cfRNA, scRNA-seq and NanoString matrices or feed NanoString features to the current HLA/CAR/antigen predictor. Until an assay-specific real-data model is separately approved and independently evaluated, the only prediction/simulation step in the demonstration must be clearly labelled **synthetic/simulator output**. Real-cohort portions of the demonstration are limited to provenance, QC, sample mapping and separate assay-specific preprocessing.

## 3. Preflight gates

All gates below must pass before any partner-site run:

| Gate | Required evidence | Stop condition |
|---|---|---|
| Governance | Written data-use permission and institution-specific ethics/privacy determination where required | Data rights or permitted purpose unclear |
| Release freeze | Commit, image digests, model hash, dependency versions, dataset checksums | Any unpinned component |
| Access control | Named accounts and demonstrated least-privilege RBAC | Unauthorized data access succeeds |
| PHI controls | Approved de-identification/pseudonymization; production encryption and key-management proof if PHI is permitted | PHI can be stored/read without approved controls |
| Data integrity | Manifest, SHA-256, 1:1 sample crosswalk, endpoint audit, patient-level split manifest | Sample mismatch, duplicate patient, leakage or unreviewed labels |
| Operations | Monitoring, audit export, backup and restore, failure/recovery test | Failed restore, missing audit events or unexplained service failure |

## 4. End-to-end demonstration script

Record each command, UTC timestamp, operator role, output path, exit status, and hash.

1. Authenticate with a named least-privilege research account.
2. Import an institution-approved, de-identified cohort manifest.
3. Verify source URL, retrieval date, license/governance note, file size and SHA-256.
4. Run assay-specific quality control and produce the QC/provenance report.
5. Reconcile sample, patient pseudonym and endpoint mappings; review exclusions and missing labels.
6. Generate a patient-level split manifest. Verify no patient appears in more than one split.
7. Run the approved workflow for the matching assay. Do not use an incompatible model or combine different assays.
8. For the existing CAR design/simulation module, use a clearly labelled synthetic test case unless a validated assay-specific predictor has been approved.
9. Review all outputs, uncertainty, limitations and non-clinical-use statement with a research user.
10. Export the reproducibility bundle: code/commit, model and container hashes, dataset manifest, QC and split reports, run logs, metrics, and audit events.
11. Execute service restart, failed-job recovery and backup/restore checks.
12. Have the host team review deviations and sign the environment acceptance record.

## 5. Acceptance criteria to pre-register with the host site

The partner and CellForge team must agree numerical thresholds before the run. At minimum:
- 100% traceability for files and model artifacts.
- 100% patient-level split exclusivity and reproducibility.
- No cross-assay feature pooling.
- No unauthorized access in the agreed RBAC matrix.
- Complete audit trail for data import, analysis execution and export.
- A successful end-to-end run on the intended host environment.
- Recovery and restore evidence for the agreed failure scenarios.
- Host researcher confirms that the workflow and outputs fit the documented research task.

Do not invent a latency or usability threshold after observing results. Record baseline and target values in the signed run sheet before execution.

## 6. Evidence package and sign-off

Store the following under a versioned, access-controlled evidence folder:
- Site/environment description and approved intended-use statement.
- Data-use/ethics determination and dataset manifest.
- Release, model, image and dependency hashes.
- Complete run log, QC/provenance, split report and audit export.
- Screenshots or recordings only with institutional/participant permission.
- Failure/recovery and restore evidence.
- Deviations, issue log, remediations and retest results.
- Host-team acceptance signed by an accountable research lead.

### Execution record

| Field | To be completed during actual partner-site run |
|---|---|
| Institution / site | NOT YET RECORDED |
| Host environment | NOT YET RECORDED |
| Approved data and governance reference | NOT YET RECORDED |
| Frozen CellForge commit / image digest | NOT YET RECORDED |
| Run identifier and date | NOT YET RECORDED |
| Deviations and issues | NOT YET RECORDED |
| Host research lead / acceptance | NOT YET RECORDED |

**Current determination:** protocol prepared; a relevant research environment has not yet been demonstrated. CI and local container tests do not close this gate.

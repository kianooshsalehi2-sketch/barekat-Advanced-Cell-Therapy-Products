# CellForge engineering quality and security evidence

> **Historical evidence notice (2026-12-29):** this dated evidence snapshot covers an earlier authentication-enabled codebase and its prior CI runs. The current dashboard-only branch removed account/login/RBAC code. Historical test results remain records of the then-tested commit and are not evidence that the present branch has authentication.

**Snapshot date:** 2026-12-18  
**Working branch:** `security/stage-9-hardening`  
**Snapshot commit:** `67a0f8522a9adcee6bb6b3574157281475ea3093`  
**Scope:** engineering quality, application security, staging reliability, data integrity and evidence traceability.  
**Release decision:** **Not approved for clinical use or production release. Overall TRL-5 remains NOT VERIFIED.**

## 1. Verified CI and staging evidence

The following full CI run completed successfully on commit `731c01bd3d6269f859ce7055bce70d6fe5fd6567`:

- [CI run 50289750656](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50289750656) — all eight jobs succeeded:
  - Lint and unit tests
  - Data leakage and provenance audit
  - Research-only public cohort assessment
  - GSE248835 research intake
  - Docker build and runtime checks
  - TRL-5 supporting software verification
  - Separate GSE325315 cfRNA research baseline

The Docker job completed the API image build, confirmed that development tools were excluded from the runtime image, loaded and exercised the versioned v2 research-only model in the container, and completed the staging Compose workflow with PostgreSQL, Redis, MinIO, API and Celery Worker.

The staging recovery script restarted API, PostgreSQL, Redis, MinIO and the Worker and emitted the terminal `OPERATIONAL RECOVERY PASS` marker. The S3-compatible object round-trip and end-to-end research plan checks passed. These are ephemeral CI staging results, not proof of a production deployment or real-world uptime.

## 2. Image, configuration and scoped DAST evidence

Artifacts from the successful Docker job:

- Trivy image report: `cellforge-trivy-security-evidence` (artifact 17224715718)
- Scoped DAST/TCP report: `cellforge-local-dast-network-scan-evidence` (artifact 17224177899)
- Staging Compose recovery log: `cellforge-staging-compose-recovery-evidence` (artifact 17223623335)

Reviewed Trivy JSON contained:
- 0 HIGH/CRITICAL OS/library vulnerability findings under the workflow's configured severity filter.
- 0 image secrets.
- 0 HIGH/CRITICAL Docker/repository misconfiguration findings.
- 0 secrets in the scanned repository filesystem.

The workflow does not claim that all LOW/MEDIUM vulnerabilities or all possible deployment misconfigurations are absent. The scan is scoped to the built CI image and repository configuration at the tested commit.

The ZAP baseline report contained two Informational alerts and no High or Medium risk alerts. It identified cacheable responses at the public root/API namespace 404 paths; the API health paths were already non-storable. The Nmap check was limited to loopback TCP port 8000 and confirmed the expected local API listener. This was not an external network penetration test.

Follow-up code changes now set `Cache-Control: no-store, private` on API namespace roots and all error responses, while retaining `Vary: Authorization` for API paths. Regression tests cover `/`, `/api`, and `/api/v1`. Changes are in commits `2b4689c5ca833d45bebdf5d244c150b496a6a4d0` and `9676e1d75b63d4b2b9ce0b01ad4ec4d64c3c9eee`. A fresh ZAP run against these changes is pending.

## 3. Application security evidence

Security workflow run [50289741008](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50289741008), on commit `731c01bd3d6269f859ce7055bce70d6fe5fd6567`, completed these controls successfully:

- Internal application-layer adversarial regression suite: **110 passed**.
- Bandit SAST: **No issues identified** at the workflow's configured thresholds.
- `pip-audit`: no known vulnerabilities in the 97 resolved distributions audited.

The internal test suite covers JWT tampering/algorithm confusion, authentication, role hierarchy, rate limiting, request framing and body bounds, input reflection, storage-path traversal, worker confinement, PHI encryption, KMS fail-closed behavior, key rotation checks and same-origin policy. It is an in-process ASGI suite, not an independent external penetration test.

### Full Git history secret scanning

The first full-history Gitleaks scan inspected 1,731 commits and reported 21 `generic-api-key` detections. Each location was reopened at its introducing commit and classified as a research/catalogue identifier, SHA-256 checksum, deterministic non-production test key, deliberately invalid authentication test input, or clinical feature label. No live operational credential was identified in the matched lines.

Sixteen exact, start-to-end anchored regex exceptions now cover only those reviewed values. No additional path or commit-wide exclusions were added for this finding set. The triage and exit criteria are documented in [SECURITY_FULL_HISTORY_SECRET_SCAN.md](SECURITY_FULL_HISTORY_SECRET_SCAN.md).

The new full-history scan must complete successfully on the snapshot commit before this control is marked closed. A prior incremental scan of only the latest commit is not a substitute.

## 4. PHI and identity protection

The code implements AES-GCM authenticated encryption for PHI fields and supports a KMS envelope mode using per-value AES-256 data-encryption keys. Production/staging startup is configured to fail closed unless PHI encryption is enabled and KMS metadata, automatic rotation and runtime GenerateDataKey/Decrypt permissions validate. Tests cover encryption, associated-data binding, legacy rewrapping and failure behavior.

**Important evidence boundary:** KMS tests use a controlled fake client. No live cloud KMS/HSM key ARN, IAM/workload identity policy, key rotation event, production audit trail or independent key-custody attestation was supplied in this CI evidence. The KMS/HSM operational gate remains open.

HLA, antigen expression and sensitive design/simulation/protocol payload columns are mapped to encrypted SQLAlchemy types. Patient identifiers and resource references remain plaintext lookup fields and must be opaque pseudonymous identifiers; real names, MRNs, national identifiers or direct identifiers must not be submitted. Audit events must not be used to store direct identifiers.

A separate RBAC correction now requires clinician-level or higher access to read patient profiles (which return HLA and antigen-expression data). The route change is commit `68cd600e9b56ddea673039578472bbfff5a5c1eb`; the viewer denial regression expectation is commit `67a0f8522a9adcee6bb6b3574157281475ea3093`. Latest CI re-execution is pending.

## 5. Data and model evidence boundaries

The current real-cohort workflow assessed a primary cohort of 51 samples and an external set of 20 samples. The best reported external AUC was 0.73 with a 95% interval of 0.48–0.94 for a cell-frequency plus TNFA-pathway feature set. These data do not contain the complete HLA, eight-antigen and CAR-product feature contract required by CellForge v2; this result is not independent validation of v2.

The GSE325315 cfRNA baseline is explicitly tracked as a separate research model/track, not as v2 clinical validation. Public dataset metadata and candidate cohort registrations do not prove access to all necessary patient-level outcomes, HLA/antigen measurements or toxicity endpoints.

The TRL-5 supporting software validator reported all pre-specified software criteria met in its test environment, but the same run explicitly emitted `Overall software TRL-5 status: NOT_VERIFIED`. Its predictive metrics rely on generated synthetic cohorts and internal system checks. They do not establish clinical validity, multicenter validation or actual researcher use.

## 6. Changes awaiting re-verification on the snapshot commit

The following changes are in the current branch snapshot but have not yet received a completed CI/Security run in the evidence reviewed for this document:

1. Exact-match Gitleaks false-positive exceptions and the full-history scan policy test.
2. Non-storable cache headers on API namespace roots and error responses.
3. Clinician-level RBAC for patient-profile reads and the viewer-denial regression expectation.

The corresponding CI and Security workflows have been queued for commit `67a0f8522a9adcee6bb6b3574157281475ea3093`. Do not treat earlier green checks as proof that this newer snapshot has passed.

## 7. Remaining external evidence gates

- Independent multicenter clinical validation using the locked CellForge v2 feature contract.
- Adequate independent cohorts for CRS, ICANS and ICAHT endpoints and their grading/time windows.
- Demonstration and evaluation by real research users in a relevant research environment.
- Live KMS/HSM operational evidence and auditable key custody/rotation.
- Independent external infrastructure/network penetration assessment.
- Production backup/restore, disaster recovery and sustained operational evidence.

**Conclusion:** the branch has materially stronger software, security and staging evidence. The latest full snapshot still awaits CI/Security re-verification, and the external scientific, operational and independent-assessment gates remain open. CellForge v2 remains research-only; TRL-5 is not verified.

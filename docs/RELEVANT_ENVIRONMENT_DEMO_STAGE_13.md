# Stage 13 — Relevant-Environment Demonstration Evidence (CellForge)

**Purpose:** define a reproducible, auditable demonstration workflow for CellForge in a relevant research environment. This demonstration is research-only and does not authorize clinical use, treatment selection, or patient-facing recommendations.

## 1. Demo scenario and boundary

Scenario: a research participant opens the dashboard-only console in a controlled, isolated environment, enters a synthetic research profile, submits a CAR design and research therapy-plan request, and reviews the research-only output and protocol draft.

**Current product state:** the dashboard has no user-account structure, login, registration, session, or role-based authentication. All research API routes are currently accessible without account credentials. Consequently, this demo must run only on a host/network isolated from public access.

**Data boundary**
- Use synthetic records only for this scripted demonstration.
- Never enter real PHI, patient identifiers, or clinical records into this demo.
- Do not use PBMC exploratory baseline outputs as validation of CellForge v2 HLA/antigen feature schema.
- Expected output must retain research_only=true, clinical_use_allowed=false, and treatment_decision_support_allowed=false.

## 2. End-to-end workflow

1. Confirm the dashboard-only app is deployed in an isolated research environment, debug is disabled, and the current commit/image is recorded.
2. Confirm readiness reports healthy dependencies and identifies the model as research-only.
3. Open /dashboard/ directly; no login step or credentials are required.
4. Create synthetic patient STAGING_E2E_1 with example HLA-A*02:01 and synthetic antigen expression inputs (CD19 80%, HER2 20%).
5. Request the CARv2 research therapy-plan endpoint.
6. Verify model output is in range [0,1], model version is v2, protocol steps are present, and clinical-use guardrails are asserted.
7. Verify S3-backed object round-trip for synthetic profile/design/simulation/protocol artifacts.
8. Verify Celery worker responds to ping and execute operational recovery check.
9. Record run ID, commit SHA, workflow run links, UTC timestamps, service versions, pass/fail for each assertion, and sanitized logs/artifact digests.
10. Tear down the ephemeral Compose stack and remove run-scoped synthetic data. Confirm cleanup.

## 3. Executable path in repository

- scripts/staging_smoke_test.sh — builds API/worker images, creates run-scoped synthetic data and temporary infrastructure secrets, provisions PostgreSQL/Redis/MinIO, migrates DB, checks readiness, exercises public research APIs, validates research-only guardrails, verifies object-storage round-trip, checks Celery, runs operational recovery, then tears down and cleans up.
- scripts/operational_recovery_check.sh — worker and service recovery validation.

Run from repository root in an isolated Docker-capable staging runner:

```bash
bash scripts/staging_smoke_test.sh
```

The script exits non-zero on failed assertions and prints compose logs on failure. A successful exit and matching CI job conclusion are required to mark automated E2E execution as PASS.

## 4. Evidence checklist

| Evidence item | Required proof | Status rule |
|---|---|---|
| Demo scenario | Synthetic-data-only scenario and isolated unauthenticated access documented | Defined |
| Workflow | API calls and assertions exercised by staging smoke script | Automated test evidence required |
| Environment | Commit SHA, Docker/Compose versions, service readiness | Record in run evidence |
| E2E execution | CI job/run URL, timestamps, exit status | PASS only on completed success |
| Guardrails | Research-only flags checked on readiness, simulation, design and protocol | All assertions must pass |
| Persistence | Synthetic object-store round-trip assertions | PASS only on complete expected prefixes |
| Recovery | Celery ping and operational recovery script | PASS only if both complete |
| Traceability | Sanitized logs, evidence artifact names and SHA-256 digests | No secrets/PHI in artifacts |
| Cleanup | Stack teardown and run-scoped data removal | Verify success |
| Human research-user demo | Participant consent/approval, task observations, feedback, signed record | OPEN until real research users perform and document the session |

## 5. Evidence record template

- Demo run ID:
- Repository branch and commit SHA:
- CI workflow run URL / job:
- Environment and service versions:
- Start/end timestamps (UTC):
- Scenario operator code (no personal identifiers):
- Readiness check:
- Dashboard-only access check:
- Research-only safety assertions:
- S3 object round-trip:
- Worker ping / recovery:
- Sanitized log artifact + SHA-256:
- Cleanup result:
- Deviations / corrective actions:
- Research-user feedback artifact (if applicable):
- Reviewer sign-off:

## 6. Acceptance and limitations

Automated staging E2E acceptance requires the entire staging smoke test to pass, evidence to be traceable to a commit/run, artifacts to be sanitized, and teardown/cleanup to succeed.

**Important distinction:** a scripted staging demonstration is evidence of software workflow execution, not proof of a real-user relevant-environment demonstration. Human research-user execution, recorded feedback, institutional/environment approval, independent review, and clinical/biological validation remain separate evidence requirements.

**Security limitation:** because this iteration has no authentication, it is not suitable for public, multi-user, production, or identifiable-patient-data deployment.

# CellForge six-area engineering readiness matrix

**Scope:** research-only software prototype. This matrix tracks engineering work and external release gates; it does not certify clinical readiness, regulatory compliance, or absence of vulnerabilities.

| # | Area | Engineering work in repository | Evidence / verification | Remaining gate |
|---|---|---|---|---|
| 1 | CI and regression quality | Python lint/unit/security suites; dashboard regression checks; external JavaScript syntax check; duplicate-run concurrency control | [CI workflow](../.github/workflows/ci.yml), [Security workflow](../.github/workflows/security.yml) | Obtain green results on the exact final branch commit; inspect and resolve every failed/skipped job. |
| 2 | Deployment and recovery | Staging runbook; ephemeral Compose smoke; service restart recovery; PostgreSQL dump/restore fingerprints; synthetic S3 round-trip; redacted machine-readable recovery evidence report with source-log SHA-256 and fail-closed missing-evidence status | [Staging runbook](STAGING_OPERATIONS_RUNBOOK.md), [recovery script](../scripts/operational_recovery_check.sh), [backup/restore script](../scripts/backup_restore_smoke_test.sh), [evidence summarizer](../scripts/summarize_recovery_evidence.py) | Execute against the owner-controlled staging deployment; perform and evidence a retained/off-site database plus object-store restore; measure owner-approved RPO/RTO. The CI report intentionally does not close these external gates. |
| 3 | Security and encryption | Existing DB-backed RBAC, rate limits, encryption controls, secret/dependency/static scans; strict dashboard CSP; account token-version revocation on logout | [Threat model](THREAT_MODEL_STAGE_9.md), [security runbook](SECURITY_STAGE_9.md) | Verify live KMS/key custody, TLS, cloud IAM, network segmentation and immutable audit sink; complete independent external penetration test. |
| 4 | Dashboard and researcher UX | Authenticated console; external CSS/JS; CSP; complete v2 input panel; safer integer validation; server-side logout/revocation; accessible status/error regions | [Dashboard](../static/index.html), [UI regression tests](../tests/test_research_console_ui.py) | Run browser-level QA on the exact staging image and confirm all role, empty-input, error, session-expiry and logout flows. |
| 5 | Intended-researcher testing | Protocol, seven task scenarios, acceptance criteria, SUS measurement plan and per-session record template | [Acceptance protocol](RESEARCH_USER_ACCEPTANCE_PROTOCOL.md), [session record](RESEARCH_USER_SESSION_RECORD.md) | Recruit 3–5 representative researchers; obtain consent; complete sessions; remediate critical/high usability or safety issues; calculate and archive results. |
| 6 | Independent penetration test | Scope, test boundary, accounts/roles, prohibited actions, required coverage and report acceptance criteria; provider procurement checklist | [Pen-test scope](INDEPENDENT_PENETRATION_TEST_SCOPE.md), [provider checklist](PENETRATION_TEST_PROVIDER_CHECKLIST.md) | Owner signs authorization, appoints a qualified independent provider, supplies staging URL/commit/image digest and receives an accepted final report plus critical/high retests. |

## Release decision

- **Engineering status:** implementation and test scaffolding are present for all six areas; latest-commit CI and security results must be checked before approval.
- **Operational status:** no owner-controlled long-lived staging deployment, measured RPO/RTO, or off-site restore evidence is implied by the repository smoke tests.
- **Human validation:** no external researcher sessions are implied by a prepared protocol or blank session template.
- **Independent assurance:** no third-party penetration test is implied by automated security tools or a prepared scope.
- **Scientific status:** model v2 remains research-only. Software and usability evidence do not establish biological or clinical validity for response, CRS, ICANS or ICAHT.

Do not mark this matrix fully closed until every remaining gate in the table has source-backed evidence recorded by the responsible owner.

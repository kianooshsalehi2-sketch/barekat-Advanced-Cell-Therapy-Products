# CellForge six-area engineering readiness matrix

**Scope:** research-only software prototype. This matrix tracks engineering work and external release gates; it does not certify clinical readiness, regulatory compliance, or absence of vulnerabilities.

| # | Area | Engineering work in repository | Evidence / verification | Remaining gate |
|---|---|---|---|---|
| 1 | CI and regression quality | Python lint/unit/security suites; dashboard regression checks; external JavaScript syntax check; duplicate-run concurrency control | [CI workflow](../.github/workflows/ci.yml), [Security workflow](../.github/workflows/security.yml) | Obtain green results on the exact final branch commit; inspect and resolve every failed/skipped job. |
| 2 | Deployment and recovery | Staging runbook; ephemeral Compose smoke; service restart recovery; PostgreSQL dump/restore fingerprint check; synthetic S3 round-trip; environment guard before destructive recovery checks | [Staging runbook](STAGING_OPERATIONS_RUNBOOK.md), [recovery script](../scripts/operational_recovery_check.sh), [backup/restore script](../scripts/backup_restore_smoke_test.sh) | Execute against the owner-controlled staging deployment; perform and evidence a retained/off-site database plus object-store restore; measure approved RPO/RTO. |
| 3 | Security and encryption | API request rate limits, encryption controls, secret/dependency/static scans; strict dashboard CSP; no user accounts or authentication in the current iteration | [Threat model](THREAT_MODEL_STAGE_9.md), [security runbook](SECURITY_STAGE_9.md) | Verify live KMS/key custody, TLS, cloud IAM, network segmentation and immutable audit sink; complete independent external penetration test. |
| 4 | Dashboard and researcher UX | Dashboard-only console; external CSS/JS; CSP; complete v2 input panel; safer integer validation; accessible status/error regions | [Dashboard](../static/index.html), [UI regression tests](../tests/test_research_console_ui.py) | Run browser-level QA on the exact staging image and confirm dashboard navigation, empty-input, error, and research-only notice flows; verify the unauthenticated environment remains isolated. |
| 5 | Intended-researcher testing | Research-user demo protocol, seven task scenarios, acceptance criteria, SUS measurement plan and per-session record template (without sign-in/session tasks) | [Research-user demo protocol](RESEARCH_USER_DEMO_PROTOCOL_STAGE_13B.md) | Recruit 3–5 representative researchers; obtain consent; complete sessions; remediate critical/high usability or safety issues; calculate and archive results. |
| 6 | Independent penetration test | Scope, network boundary, prohibited actions, required coverage and report acceptance criteria for an unauthenticated dashboard; provider procurement checklist | [Pen-test scope](INDEPENDENT_PENETRATION_TEST_SCOPE.md), [provider checklist](PENETRATION_TEST_PROVIDER_CHECKLIST.md) | Owner signs authorization, appoints a qualified independent provider, supplies staging URL/commit/image digest and receives an accepted final report plus critical/high retests. |

## Release decision

- **Engineering status:** implementation and test scaffolding are present for all six areas; latest-commit CI and security results must be checked before approval.
- **Operational status:** no owner-controlled long-lived staging deployment, measured RPO/RTO, or off-site restore evidence is implied by the repository smoke tests.
- **Human validation:** no external researcher sessions are implied by a prepared protocol or blank session template.
- **Independent assurance:** no third-party penetration test is implied by automated security tools or a prepared scope.
- **Scientific status:** model v2 remains research-only. Software and usability evidence do not establish biological or clinical validity for response, CRS, ICANS or ICAHT.

Do not mark this matrix fully closed until every remaining gate in the table has source-backed evidence recorded by the responsible owner.

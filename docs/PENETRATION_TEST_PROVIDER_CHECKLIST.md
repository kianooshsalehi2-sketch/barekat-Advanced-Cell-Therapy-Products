# CellForge — Independent Security Provider Checklist (Dashboard-only)

## Provider qualifications

| Requirement | Evidence requested | Status |
|---|---|---|
| Independent web/API security assessment experience | Relevant redacted sample report / references | Pending |
| Docker/container and cloud deployment security experience | Relevant experience | Pending |
| Named assessor and lead | Names/roles and qualifications | Pending |
| Written methodology and scope | Proposed test plan | Pending |
| Reporting and Critical/High retest capability | Deliverables and schedule | Pending |

## Target details (owner to provide)

- Isolated staging URL/host:
- Repository commit SHA and image digest:
- Test window:
- Cloud account/tenant/host identifiers:
- Owner authorization contact:
- Synthetic test data only:
- Public network exposure: prohibited unless separately approved and bounded in writing.

## Required test checklist

- [ ] Unauthenticated API/dashboard exposure and perimeter/network isolation.
- [ ] OWASP web/API risks: injection, XSS, CSRF as applicable, SSRF, path traversal, IDOR/resource enumeration, mass assignment, information disclosure.
- [ ] API throttling and payload limits, including expensive evaluation and batch routes.
- [ ] PHI encryption at rest, key management/configuration, storage permissions, backups and recovery.
- [ ] Audit sanitization, health/metrics exposure and security headers/CSP/CORS.
- [ ] Docker image/runtime hardening, non-root user, secrets and dependency vulnerabilities.
- [ ] CI/CD supply-chain and secret handling.
- [ ] Explicitly document that the current product iteration has no account/login/session/RBAC subsystem; do not report account-flow testing as completed.

## Prohibited actions

No denial-of-service, destructive changes, persistence, social engineering, phishing, credential harvesting, production access, third-party target testing, or real patient data. Use non-destructive proof-of-concept steps and synthetic data only. Stop immediately on discovery of real patient data, production traffic, or any out-of-scope asset.

## Required report

1. Executive summary and risk-prioritized findings.
2. Target commit SHA, image digest, environment and test window.
3. Scope and methodology, including tests not performed.
4. Reproducible sanitized evidence and remediation guidance.
5. Explicit unauthenticated access findings and network-boundary analysis.
6. Critical/High retest outcomes.

Provider procurement remains pending until the system owner authorizes a defined isolated target and accepts the proposed scope.

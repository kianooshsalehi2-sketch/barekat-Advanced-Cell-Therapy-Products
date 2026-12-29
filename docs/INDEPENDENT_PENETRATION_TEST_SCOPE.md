# CellForge — Independent Security Assessment Scope (Dashboard-only iteration)

## 1. Objective

Obtain an independent security assessment of the CellForge research dashboard and API, Docker Compose staging deployment, input-validation boundaries, data-handling and encryption controls, network exposure, operational configuration, and abuse-resistance controls.

**Current implementation state:** account registration, login, logout, session tokens, user model, and RBAC have been removed from the current branch. The dashboard and research APIs are unauthenticated. This is a material security limitation and must be treated as an explicit finding/risk, not as an authentication test omission.

Automated CI, SAST, SCA, DAST, and internal regression tests are supporting evidence only; they are not a substitute for independent assessment.

## 2. Authorized target and boundaries

| Field | Value |
|---|---|
| Product | CellForge research-only dashboard/API |
| Environment | Owner-controlled isolated staging only |
| URL / host / tenant | To be supplied by system owner |
| Repository commit SHA | To be supplied and frozen before test |
| Image digest | To be supplied |
| Test window | To be agreed in writing |
| Test operator | Independent provider |
| Data | Synthetic only; no real PHI |
| Authorization | Written owner authorization required |

Do not test public production services, third-party systems, or infrastructure outside the exact written scope.

## 3. Required coverage

1. Unauthenticated surface mapping and exposure risk: identify every API and dashboard route accessible without identity; assess network perimeter and whether public reachability is possible.
2. OWASP web/API risks: injection, XSS, CSRF where applicable, SSRF, unsafe deserialization, path traversal, IDOR/resource enumeration, mass assignment, request smuggling/framing, malformed input, and information disclosure.
3. API abuse-resistance: request throttling, payload/body limits, batch limits, expensive model evaluation endpoints, denial-of-service risk within non-destructive limits.
4. Research data and PHI safeguards: pseudonymous identifiers, encryption at rest, key management/configuration, storage paths, object-store permissions, audit trail sanitization, backups and recovery.
5. Docker/runtime: image hardening, non-root execution, secret exposure, container/network boundaries, dependency and OS package vulnerabilities.
6. CORS, CSP, security headers, TLS termination and trusted-proxy configuration.
7. Metrics, health and audit endpoints: confirm intended exposure, sensitive data leakage, and safe deployment boundaries.
8. CI/CD supply chain: dependency pinning, build artifacts, secret scanning and workflow permissions.

## 4. Prohibited activities

No denial-of-service, destructive changes, persistence, social engineering, phishing, credential harvesting, production access, third-party target testing, or use of real patient data. Use non-destructive proof-of-concept steps and synthetic data only. Stop immediately on discovery of real patient data, production traffic, or any out-of-scope asset.

## 5. Deliverables and acceptance

- Executive summary and prioritized findings (Critical/High/Medium/Low).
- Reproducible evidence with request/response excerpts sanitized of secrets and data.
- Explicit assessment of the unauthenticated dashboard/API exposure and deployment controls.
- Remediation guidance, scope limitations, and tested commit/image identifiers.
- Retest report for Critical/High findings after remediation.

A report is accepted only when scope, commit/image, methodology, evidence, limitations and findings are explicit; Critical/High findings are remediated and independently retested or formally risk-accepted by the system owner.

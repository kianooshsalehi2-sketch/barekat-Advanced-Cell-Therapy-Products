# Independent penetration-test scope and rules of engagement

**Status:** PREPARED — independent third-party testing has not been performed.  
**System:** CellForge research-only software prototype.  
**Required tester:** qualified independent application / infrastructure security provider.

## 1. Objective

Obtain an independent, authenticated security assessment of the CellForge API, browser research console, Docker Compose staging deployment, access-control model, encryption boundaries, and operational configuration. Automated CI, SAST, SCA, DAST, and internal adversarial tests are supporting evidence only; they are not a substitute for this assessment.

## 2. Authorized target boundary

The owner must complete and sign the following before testing:

| Field | Required value |
|---|---|
| Target staging base URL | To be supplied by system owner |
| Exact release commit / image digest | To be recorded |
| Cloud account / host / tenant | To be supplied |
| Permitted source IPs | To be supplied |
| Testing window and timezone | To be agreed |
| Emergency contact | To be supplied |
| Written authorization / contract ID | To be supplied |
| Tester organization and lead | To be supplied |

Only the explicitly listed owner-controlled staging targets are in scope. No public third-party CAR-T portals, author institutions, data providers, email systems, GitHub service infrastructure, or other external systems are in scope.

## 3. Test accounts and data

The system owner should provision distinct accounts for:
- viewer;
- clinician;
- scientist;
- administrator.

Use synthetic patient profiles and synthetic credentials only. No real patient records, direct identifiers, production data, or production secrets may be used. The tester must not copy, retain, or export data beyond the agreed evidence package.

## 4. Required technical coverage

1. Authentication: login throttling, password policy, token signature/expiry, inactive accounts, account enumeration, session handling, and logout behavior.
2. Authorization: role escalation, IDOR, cross-patient/resource access, horizontal and vertical privilege escalation, admin-only audit access, and API route coverage.
3. Input and API abuse: injection, mass assignment, schema bypass, request smuggling where relevant, oversized/chunked bodies, parser edge cases, and rate-limit evasion.
4. Browser console: token handling, DOM-based XSS, reflected/stored XSS, CSRF assumptions, security headers, cache behavior, and error disclosure.
5. Data protection: encryption at rest, AAD/context binding, key handling, key rotation, plaintext leakage in logs, backups and exports, and object-storage authorization.
6. Storage and infrastructure: path traversal, symlink escape, S3 namespace/policy bypass, Redis exposure, database exposure, container privilege, mounted volumes, network segmentation, TLS/proxy configuration, and secret exposure.
7. Audit and observability: missing or forgeable audit events, sensitive-field leakage, log injection, and tamper resistance.
8. Dependency and supply-chain review: vulnerable packages, pinned action dependencies, container image risks, and secrets in current/history artifacts.

## 5. Safety and rules of engagement

- Written authorization must be signed before testing begins.
- Testing is limited to the agreed staging environment and approved time window.
- No denial-of-service, destructive database modification, ransomware simulation, persistence, social engineering, phishing, credential harvesting, or tests against third parties.
- Exploit validation must use non-destructive proof-of-concept steps and synthetic records.
- Stop immediately if production traffic, real patient data, or an out-of-scope system is encountered.
- Coordinate any availability impact and emergency stop through the named owner contact.
- Preserve evidence securely and delete temporary tester copies at the end of the agreed retention period.

## 6. Deliverables required from the independent tester

The final report must include:
- signed executive summary and exact scope;
- testing dates, source IPs, tools, methodologies, and limitations;
- authenticated roles and test coverage matrix;
- findings with unique IDs, severity, CVSS vector/version, affected component, reproducible evidence, impact, and remediation;
- explicit list of areas not tested;
- confirmation that no real patient data were accessed or retained;
- retest results for each remediated critical/high finding;
- tester identity, qualifications, and independence declaration.

A clean report is not equivalent to a guarantee of zero risk. Any accepted residual findings must be documented and approved by the system owner.

## 7. Completion gate

**OPEN.** This repository contains internal API security regression tests, dependency scanning, static analysis, secret scanning, and ephemeral local DAST checks. These are not an independent penetration test. Close this gate only after a qualified external tester completes the authorized assessment, issues a signed report, and critical/high findings are remediated and retested.

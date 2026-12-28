# Independent penetration-test provider checklist

This checklist is for selecting and onboarding an independent tester. It does not authorize testing. Testing must not begin until the system owner signs the rules of engagement and supplies the exact authorized targets.

## 1. Provider qualification

| Requirement | Evidence to obtain | Status |
|---|---|---|
| Independent from the development team and implementation vendor | Conflict-of-interest declaration | Pending |
| Demonstrated authenticated API and web-application testing experience | Relevant redacted sample report / references | Pending |
| Infrastructure/container/cloud testing competence | Named team and qualifications | Pending |
| Named technical lead and escalation contact | Contact details in signed contract | Pending |
| Secure evidence handling and deletion policy | Written retention/deletion terms | Pending |
| Professional indemnity / liability terms as required by owner | Contract evidence | Pending |

## 2. Owner-supplied authorization package

Complete every field before the test window:

- Legal system owner and authorizing representative:
- Exact staging base URL(s):
- Exact Git commit SHA:
- Exact container image digest(s):
- Cloud account / tenant / host identifiers:
- Allowed source IP addresses:
- Start/end date, time and timezone:
- Emergency stop contact and response channel:
- Test accounts for viewer, clinician, scientist and administrator:
- Confirmation that all records and credentials are synthetic:
- Written authorization / contract identifier:
- Backup, rollback and incident-response contact:

The owner must verify the staging environment contains no live patient data and is isolated from production. Never put passwords, API keys, private URLs or patient records in this repository.

## 3. Required test coverage

- [ ] Authentication, password handling, token expiry and server-side logout/revocation.
- [ ] Horizontal and vertical authorization, IDOR and cross-account/resource isolation.
- [ ] API input validation, mass assignment, injection, body-size and request-framing controls.
- [ ] Browser security, CSP, DOM XSS, CSRF assumptions, cache and error handling.
- [ ] Encryption at rest, key rotation, key custody and plaintext leakage paths.
- [ ] Object storage access, path traversal and namespace isolation.
- [ ] Database, Redis, containers, exposed ports, TLS, proxy and cloud IAM.
- [ ] Audit event coverage, tamper resistance and sensitive log leakage.
- [ ] Dependency, container and Git history supply-chain checks.
- [ ] Retest of every critical/high finding after remediation.

## 4. Rules of engagement

Testing is limited to the exact written scope and time window. No denial-of-service, destructive changes, persistence, social engineering, phishing, credential harvesting, production access, third-party target testing, or use of real patient data. Use non-destructive proof-of-concept steps and synthetic accounts only. Stop immediately on discovery of real patient data, production traffic, or any out-of-scope asset.

## 5. Final report acceptance

The owner should accept a final report only when it contains:

1. Signed executive summary, scope, dates, source IPs, named testers and independence declaration.
2. Exact tested commit and image digests.
3. Authenticated role matrix and coverage matrix showing tested and untested areas.
4. Findings with unique IDs, severity, CVSS vector/version, affected component, reproducible evidence, impact and remediation.
5. Explicit statement of whether any real patient data was encountered, accessed or retained.
6. Retest outcomes for all critical/high findings.
7. Residual-risk register with named owner, rationale and due date for each accepted finding.
8. Confirmation of evidence retention and deletion according to the contract.

## 6. Gate closure

Keep this gate **OPEN** until the independent report is delivered, reviewed, signed by the system owner, all critical/high findings are fixed and independently retested, and remaining risks are formally accepted. Internal CI, SAST, SCA, DAST and regression tests are supporting evidence; they do not close this gate.

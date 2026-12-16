# CellForge Security and Data-Protection Boundary

**Assessment date:** 2026-12-16  
**Current disposition:** research/development use only; staging and production startup are intentionally blocked until application-layer PHI encryption and key management are implemented and verified.

## 1. Data classification and permitted use

CellForge currently stores patient-like records containing an identifier, HLA profile and antigen-expression values. These fields may constitute protected or sensitive health information depending on their source and context.

- Use synthetic demo identifiers and public/de-identified research data only.
- Do not submit real patient identifiers, medical-record numbers, direct identifiers, or confidential patient data.
- Public research cohort endpoints return aggregate metadata and validation evidence; they do not return patient-level prediction rows.
- Model outputs remain research-only. The system is not approved for diagnosis, treatment selection, patient care, or GMP manufacturing.

## 2. Deployment fail-closed control

The configuration contains a code-level capability flag, `PHI_ENCRYPTION_IMPLEMENTED = False`. It is deliberately not an environment-variable toggle.

For both `staging` and `production`, startup is rejected unless:
1. The code-level implementation capability is enabled after the encryption work is complete and reviewed; and
2. `PHI_ENCRYPTION_ENABLED=true` is explicitly configured.

The gate currently rejects both environments because application-layer encryption, key management and migration tests are not implemented and verified. Changing only the environment variable cannot bypass the code-level gate.

Production additionally requires:
- A non-default secret key of at least 32 characters;
- `AUTH_REQUIRED=true`;
- `DEBUG=false`;
- Audit logging enabled;
- S3-compatible object storage over HTTPS;
- Non-default object-storage credentials.

This gate prevents the current application from being represented as ready for a PHI-bearing deployment. Development mode remains available for synthetic and research software testing and does not make plaintext patient-like storage safe for real data.

## 3. Implemented controls

- JWT authentication and versioned PBKDF2-HMAC-SHA256 password hashing (600,000 iterations for new hashes). Legacy 120,000-iteration hashes remain verifiable and are automatically upgraded after a successful login. All new account passwords require at least 12 and at most 128 characters. Login attempts are rate-limited through shared Redis counters before password-hash verification; only HMAC-derived IP and account/IP identifiers are used as Redis keys. Development can fall back to process-local counters when Redis is unavailable; staging and production return 503 rather than silently bypassing rate limits.
- Role hierarchy: viewer, clinician, scientist, administrator.
- Server-side role dependencies on write and research routes.
- Administrator user-directory and user lifecycle endpoints require an authenticated administrator even when development mode allows optional authentication elsewhere. Admin-created accounts have explicit roles; self-registration cannot grant privileged roles.
- Inactive accounts are rejected during login and every authenticated API request re-checks the active account record, invalidating previously issued bearer tokens after deactivation. Self-deactivation and removal/demotion of the last active administrator are blocked; account creation and role/status changes are audited.
- Workspaces and projects are owner-scoped. Authenticated patient, CAR design, simulation, protocol and batch endpoints enforce project ownership; project IDs are stored on resource rows and object-storage keys are namespaced by project. Legacy rows with NULL project scope are deliberately inaccessible through authenticated project-scoped APIs until reviewed and explicitly assigned.
- Subject identifiers are not embedded in object-key path components; profile and protocol keys use deterministic SHA-256 components. Local-storage paths therefore do not interpret user-supplied identifiers as directory paths. Storage keys are independently checked for traversal and symlink escapes before local or S3 access.
- Audit events for patient/design/simulation/protocol/batch and project operations, including sensitive record reads, carry project scope. Non-admin scientists can read only audit events for projects they own; global audit review is administrator-only.
- The asynchronous batch worker verifies the job/project association and refuses work for archived or missing projects before creating research artifacts.
- API and Celery worker containers run with fixed non-root UID/GID `10001`, `no-new-privileges`, and all Linux capabilities dropped. Research cohort inputs are mounted read-only; uploads, model artifacts and processed work are separated into dedicated persistent Docker volumes.
- These logical application-level authorization controls are not a substitute for field/object encryption, infrastructure isolation, or a PHI compliance review.
- User-directory responses exclude password hashes.
- Audit events are recorded for user lifecycle actions and project-scoped record creates/reads.
- Research cohort endpoints expose allow-listed metadata and aggregate validation results only.
- Model release remains fail-closed without an independently validated, hash-bound report and matching model artifact.
- Production configuration rejects weak secrets, optional authentication, debug mode, disabled audit, local storage, non-HTTPS S3 endpoints and default S3 credentials.
- Dashboard bearer tokens are held in page memory, cleared on sign-out/reload, and sent only to the same-origin `/api/v1` path. Dashboard controls are role-gated; server-side authorization remains authoritative.
- API responses now carry defensive browser headers and sensitive API/metrics responses are marked `Cache-Control: no-store`. The Prometheus endpoint requires an administrator token whenever authentication is required (staging/production).
- CI security controls include Bandit static analysis (a blocking medium/high severity and medium/high confidence gate plus a complete non-blocking findings inventory), pip-audit dependency vulnerability checks, and an OWASP ZAP OpenAPI-driven active API scan against an isolated ephemeral development stack. The full Bandit JSON report is retained as a CI artifact so low-severity findings remain visible. Public cohort downloads enforce HTTPS plus an explicit NCBI/GitHub-host allow-list, including redirect targets, and BioSample XML is parsed with `defusedxml`. These automated checks do not replace an independent, authenticated penetration test.
- Bandit full-inventory findings are retained as a CI artifact. The two remaining low-severity findings are B404/B603 in `validation/runner.py`: a fixed internal validation module is launched with `sys.executable`, a literal argument vector, `shell=False`, a repository-root working directory and a 600-second timeout. No request-derived or user-controlled values enter the command. These are documented residual static-analysis warnings, not suppressed findings.

## 4. Known security gaps — deployment blockers

| Area | Current state | Required work |
|---|---|---|
| PHI encryption at rest | Not implemented for database fields or object payloads | Field-level encryption, key versioning/rotation, migration and recovery tests |
| Key management | No KMS/HSM-backed key lifecycle verified | Managed secret/key service, rotation, access policy and recovery procedure |
| Database volume encryption | Not verified by this application | Verify managed-database encryption and backup encryption in the target environment |
| Object-storage encryption | HTTPS endpoint is required in production; server-side encryption/key policy not verified | Configure and verify encryption at rest, bucket policy and access logging |
| API transport TLS | External TLS termination not provisioned by this repository | Configure HTTPS ingress, secure headers and certificate lifecycle |
| Audit integrity/retention | Audit events include project scope and are filtered by project owner; tamper resistance and retention policy are not established | Append-only/immutable audit sink, retention schedule and access review |
| Project tenant isolation | Authenticated patient, design, simulation, protocol and batch routes require owner/admin project access; object keys use project prefixes; cross-project negative tests are added | Independent authorization review and operational access-control validation; this does not replace PHI encryption |
| Secrets management | Environment-based configuration | Use a managed secrets service; remove development defaults from deployed environments |
| Login abuse protection | Redis-backed shared ceiling of 60 attempts/IP/minute and 10 attempts per account/IP/15 minutes; keys are HMAC pseudonyms and non-development environments fail closed if Redis is unavailable | Add adaptive multi-source password-spray detection, alerting and operational review; per-account global lockout is deliberately not used to avoid trivial account-denial attacks |
| Staging configuration | Earlier guards applied only to production, not staging | Staging and production now share strong-secret, mandatory-auth, debug-off, audit-on, HTTPS S3 and non-default credential checks |
| Operational security | Automated SAST, dependency audit and unauthenticated API DAST are in CI; independent authenticated penetration test, threat model and incident-response exercise are not recorded | Complete independent authenticated penetration test, threat model and incident runbook |

## 5. Security acceptance criteria

Do not enable PHI-bearing staging or production until all of the following are evidenced:

1. Encryption is applied to all sensitive database fields and object payloads, including identifiers and related records.
2. Key management supports separation of duties, versioning, rotation, backup and recovery.
3. Existing plaintext data can be migrated safely, with integrity verification and rollback.
4. Database backups and object storage are encrypted at rest; transport encryption is verified end-to-end.
5. RBAC and project ownership are tested for patient, design, simulation, batch-job and audit access; the audit trail is protected against unauthorized modification.
6. Secrets are sourced from an approved secret manager and are not committed or logged.
7. Retention, deletion, access review and incident-response procedures are documented and tested.
8. Independent security review confirms the controls in the target deployment environment.

A successful CI run or a configuration flag alone does not satisfy these criteria.

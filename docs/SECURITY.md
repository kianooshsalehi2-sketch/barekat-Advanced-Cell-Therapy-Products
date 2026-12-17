# CellForge Security and Data-Protection Boundary

**Assessment date:** 2026-12-17  
**Current disposition:** research/development use only; AES-256-GCM field/object encryption, HMAC blind indexes and managed-key loading are implemented in code. Staging and production remain intentionally blocked until legacy database and object-store migration, key rotation/recovery, target KMS/TLS configuration and independent security review are verified.

## 1. Data classification and permitted use

CellForge currently stores patient-like records containing an identifier, HLA profile and antigen-expression values. These fields may constitute protected or sensitive health information depending on their source and context.

- Use synthetic demo identifiers and public/de-identified research data only.
- Do not submit real patient identifiers, medical-record numbers, direct identifiers, or confidential patient data.
- Public research cohort endpoints return aggregate metadata and validation evidence; they do not return patient-level prediction rows.
- Model outputs remain research-only. The system is not approved for diagnosis, treatment selection, patient care, or GMP manufacturing.

## 2. Deployment fail-closed control

The code-level capability flag is `PHI_ENCRYPTION_IMPLEMENTED = True`, but it is not sufficient to authorize a deployment. For both `staging` and `production`, startup is rejected unless all of the following hold: `PHI_ENCRYPTION_ENABLED=true`, a key ring is retrieved from AWS Secrets Manager, `S3_SSE_KMS_KEY_ID` is set, Redis and Celery use `rediss://`, S3 uses HTTPS, and Alembic revision 007 plus the patient-object migration script have verified every database/object record in `phi_encryption_migration_state`. The API lifespan checks both database and object verification timestamps and fails closed if either is absent. Inline `PHI_KEYRING_JSON` is development/test only and rejected outside development.

The encryption code is implemented; end-to-end migration of an existing deployed environment and a real KMS key lifecycle have not yet been executed. Changing only the environment variable cannot bypass these checks.

Staging and production additionally require:
- A non-default secret key of at least 32 characters;
- `AUTH_REQUIRED=true`;
- `DEBUG=false`;
- Audit logging enabled;
- S3-compatible object storage over HTTPS;
- Non-default object-storage credentials.
- S3 SSE-KMS with the configured KMS key ID.
- Redis and Celery broker/result TLS (`rediss://`).

This gate prevents the current application from being represented as ready for a PHI-bearing deployment. The ORM uses AES-256-GCM envelopes with context-bound AAD; HMAC-SHA-256 blind indexes support exact-match patient lookup without plaintext database identifiers. Patient-bearing JSON objects are encrypted with object-key AAD and are written with SSE-KMS when configured. Patient-derived object-key components use a separate keyed HMAC rather than an unkeyed hash. Development mode uses a derived test key only for synthetic/demo fixtures and does not make real patient data safe.

## 3. Implemented controls

- JWT authentication and versioned PBKDF2-HMAC-SHA256 password hashing (600,000 iterations for new hashes). Legacy 120,000-iteration hashes remain verifiable and are automatically upgraded after a successful login. All new account passwords require at least 12 and at most 128 characters. Login attempts are rate-limited through shared Redis counters before password-hash verification; only HMAC-derived IP and account/IP identifiers are used as Redis keys. Development can fall back to process-local counters when Redis is unavailable; staging and production return 503 rather than silently bypassing rate limits.
- Role hierarchy: viewer, clinician, scientist, administrator.
- Server-side role dependencies on write and research routes.
- Administrator user-directory and user lifecycle endpoints require an authenticated administrator even when development mode allows optional authentication elsewhere. Admin-created accounts have explicit roles; self-registration cannot grant privileged roles.
- Inactive accounts are rejected during login and every authenticated API request re-checks the active account record, invalidating previously issued bearer tokens after deactivation. Self-deactivation and removal/demotion of the last active administrator are blocked; account creation and role/status changes are audited.
- Workspaces and projects are owner-scoped. Authenticated patient, CAR design, simulation, protocol and batch endpoints enforce project ownership; project IDs are stored on resource rows and object-storage keys are namespaced by project. Legacy rows with NULL project scope are deliberately inaccessible through authenticated project-scoped APIs until reviewed and explicitly assigned.
- Subject identifiers are not embedded in object-key path components; profile and protocol keys use a keyed HMAC-SHA-256 component. Local-storage paths therefore do not interpret user-supplied identifiers as directory paths. Storage keys are independently checked for traversal and symlink escapes before local or S3 access.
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
| PHI encryption at rest | AES-256-GCM field/object encryption, context-bound AAD, HMAC blind indexes and no-plaintext ORM types are implemented in code and covered by tests. Existing data in a target deployment has not been migrated/verified. | Execute revision 007 and object migration in isolated target staging after immutable backup; verify every declared field/object, no legacy plaintext and full read-back integrity. |
| Key management | Production code retrieves versioned key rings from AWS Secrets Manager; S3 SSE-KMS and external-key guards are implemented. No target KMS/Secrets Manager hierarchy, IAM policy, rotation or recovery drill has been verified. | Provision target key hierarchy with separate application-read and key-admin roles; verify key rotation, retained-key decryption, revocation and recovery. |
| Database volume encryption | Not verified by this application | Verify managed-database encryption and backup encryption in the target environment |
| Object-storage encryption | Patient-bearing JSON payload encryption is implemented; S3 uploads request SSE-KMS when configured and non-development startup requires an SSE-KMS key ID and HTTPS. Target bucket policy and encryption settings are not verified. | Verify bucket default encryption, SSE-KMS key policy, TLS-only access, access logging and object migration/read-back evidence in target AWS. |
| API transport TLS | External TLS termination not provisioned by this repository | Configure HTTPS ingress, secure headers and certificate lifecycle |
| Audit integrity/retention | Audit events include project scope and are filtered by project owner; tamper resistance and retention policy are not established | Append-only/immutable audit sink, retention schedule and access review |
| Project tenant isolation | Authenticated patient, design, simulation, protocol and batch routes require owner/admin project access; object keys use project prefixes; cross-project negative tests are added | Independent authorization review and operational access-control validation; this does not replace PHI encryption |
| Secrets management | PHI key material is loaded from AWS Secrets Manager in staging/production code paths; other runtime credentials still require controlled deployment injection. No target IAM separation-of-duties evidence exists. | Provision and test least-privilege secret access, role separation, rotation, audit logs and deployment secret injection; ensure no key material appears in Git, environment files, logs or artifacts. |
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

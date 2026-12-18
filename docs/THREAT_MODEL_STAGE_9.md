# CellForge Stage 9 — Application Threat Model

**Scope:** Repository application code, REST API, authentication/authorization, database and object storage access, Redis-backed rate limiting, CI dependency supply chain, and the ephemeral Docker Compose staging environment.

**Out of scope:** Production hosting provider, hospital networks, IdP/SSO, external KMS/HSM, TLS termination, corporate endpoints, human processes, and third-party vendor infrastructure. Those require environment-specific assessment.

## 1. Security objectives and protected assets

| Asset | Security objective | Current protection |
|---|---|---|
| Patient HLA and antigen profiles | Confidentiality and integrity | AES-256-GCM in ORM columns and JSON object payloads; column/object context is authenticated as AAD |
| CAR designs and simulation outputs | Confidentiality and integrity | AES-256-GCM encrypted fields and S3/local JSON objects |
| Production protocol parameters and batch results | Confidentiality and integrity | AES-256-GCM encrypted columns and JSON objects |
| User credentials and sessions | Prevent account compromise | PBKDF2-HMAC-SHA256 password hashes, JWT HS256 signature/expiry checks, bootstrap token |
| User roles and permissions | Prevent privilege escalation and IDOR | Database-backed role authorization, active-account check, patient/design ownership validation |
| Audit events | Accountability, privacy and tamper resistance | Database audit details are allowlisted; production exporter HMAC-pseudonymizes actor/resource references and writes JSONL batches to a separate S3 Object Lock COMPLIANCE bucket using SSE-KMS. Live bucket provisioning and scheduled export remain external gates |
| Model artifacts and training evidence | Prevent unsupported clinical promotion and provenance loss | Versioned artifacts, manifests, provenance checks, hard research-only release governance |
| API availability | Limit brute force and resource exhaustion | Redis atomic request limits, 1 MiB request body cap, batch/metrics limits, fail-closed Redis behavior |
| Deployment secrets and keys | Prevent credential/key exposure | Production per-value AWS KMS DEKs, startup rotation/permission checks, AWS SDK workload identity for S3, no static AWS keys, high-entropy secret validation and secret scanning |

## 2. Trust boundaries and data flow

1. Untrusted caller to API edge. Request bodies are size limited before JSON/Pydantic parsing. Unknown fields, invalid ranges, path traversal and invalid identifiers are rejected. Security headers and no-store cache policy are applied to API responses.
2. API edge to authentication/authorization. Passwords are verified with PBKDF2. JWTs are signature/expiry checked. The database role—not any role claim supplied by the token—is authoritative.
3. Application to PostgreSQL. Clinical columns use SQLAlchemy encrypted types. Existing plaintext records are converted by Alembic revision 003_phi_encryption; read paths authenticate/decrypt them using per-column AAD.
4. Application to S3-compatible/local object storage. JSON profile/design/simulation/protocol objects are encrypted before storage. Their object key and bucket are bound into AAD.
5. Application to Redis. Shared atomic counters enforce request limits across replicas. If staging/production cannot reach Redis, protected requests fail closed.
6. CI to build and validation evidence. The pipeline audits resolved dependencies, scans source/history, validates real research cohorts and data provenance, runs adversarial tests, and builds the Docker/Compose staging environment.

## 3. Threat scenarios and verification

| Threat scenario | Attack objective | Implemented mitigation | Automated evidence |
|---|---|---|---|
| Credential stuffing / brute force | Take over accounts | Per-IP auth rate limit, PBKDF2 600,000 iterations, timing padding for unknown/malformed/legacy hashes | Auth security regression tests; Redis staging E2E |
| JWT tampering / expired token | Forge a session | HS256 verification, required claims and bounded lifetime in staging/production | JWT tampering and claim tests |
| Role escalation / mass assignment | Gain admin/scientist/clinician access | Strict request schemas; role assignment restricted; current DB role is authoritative | Registration, RBAC matrix and role-claim tampering tests |
| IDOR / cross-patient object reuse | Read or mutate another patient's work | Ownership validation for design/simulation relationships; role-gated access | Cross-patient design-reuse API test |
| Patient/storage path traversal | Escape the approved storage namespace or access unrelated files/objects | Strict opaque identifier pattern, storage-layer allowlist for CellForge prefixes and object-key format, CSV evaluation confined to data/raw | Path traversal API tests, storage read/write negative tests and data-path boundary tests |
| Oversized JSON / chunked request | Exhaust memory/CPU before validation | 1 MiB ASGI request body cap for Content-Length and streamed bodies | ASGI tests for oversized declared and streamed requests |
| Rate-limit evasion via identifiers | Generate unbounded Redis keys | Route buckets collapse patient/design/job IDs; HMAC client keys | Patient-ID mutation test and multi-instance Redis test |
| Forged X-Forwarded-For | Bypass per-client rate controls | Ignore forwarding headers unless direct peer belongs to explicit TRUSTED_PROXY_IPS; parse chain right-to-left | Trusted proxy chain and spoofed direct-peer tests |
| Sensitive response caching | Recover patient data from browser/proxy cache | Cache-Control no-store, private; Pragma no-cache; Vary Authorization | API middleware cache-control test |
| PHI disclosure from database/object theft | Read raw stored clinical information | AES-256-GCM with random nonce, key ID, and AAD; startup rejects missing/invalid production keys | Ciphertext-at-rest, context-tamper, ORM and object round-trip tests; populated legacy DB migration test |
| Key rotation failure | Lose access to historical records | Keyring retains old keys during rotation; tools support dry-run and guarded apply | Old-key read/new-active-key write tests |
| Plaintext legacy object migration damages unrelated data | Re-encrypt non-CellForge files or overwrite without recovery | Prefix allowlist, dry-run, skipped-object count, explicit backup confirmation before apply | Scoped/idempotent local migration test |
| Database/object storage outage | Data loss or silent fallback | Staging/production storage and Redis fail closed | Storage and Redis outage tests; Docker Compose smoke |
| Secret or dependency compromise | Introduce malicious/known-vulnerable package or leaked credentials | Gitleaks history scan; pip-audit of resolved runtime/dev environment; Bandit SAST | Security workflow artifacts |
| Audit database tampering or privileged deletion | Remove or rewrite accountability records | Separate exporter produces redacted, HMAC-pseudonymized batches in an S3 versioned Object Lock bucket with COMPLIANCE retention, SSE-KMS and read-back SHA-256; exporter fails closed if bucket controls are absent | Fake-S3 Object Lock/retention/read-back regression suite; live AWS proof remains outstanding |
| Synthetic/model governance bypass | Expose simulator-trained model as clinical | Registry/release gates lock v2 as research-only; no clinical narrative | Data-integrity and TRL validation tests |

## 4. Security validation layers

The repository uses multiple complementary automated methods; none alone constitutes a penetration test.

- SAST: Bandit scans source; a full report is uploaded and medium/high findings fail the job.
- SCA: pip-audit --strict audits the resolved installed runtime and development distributions.
- Secret scanning: Gitleaks scans repository history.
- Adversarial regression: authentication, authorization, input validation, rate limiting, proxy trust, request sizing, cache policy, encryption and migration tests.
- Black-box staging: the Compose smoke test exercises API roles, audit sanitization, Redis rate limits, database ciphertext, and S3 object decryption.
- Data/model integrity: patient-level leakage, provenance, independent research cohort and software TRL harnesses.

## 5. Residual risk and production release gates

1. Independent penetration testing remains outstanding. No external tester has performed an authenticated, scoped penetration test. Automated SAST/SCA and internal adversarial tests do not prove the absence of exploitable vulnerabilities.
2. AWS KMS application integration is implemented: production uses per-value DEKs, checks customer-managed key state, automatic rotation and GenerateDataKey/Decrypt permissions at startup. Production S3 can use the SDK workload-identity chain and rejects static AWS credentials. Live key custody, workload-role identity, IAM/key policies, HSM controls and cloud-account evidence remain outstanding; CI only uses mocked cloud clients.
3. User account PII is not application-encrypted. User email and full name are stored as ordinary account fields for authentication/display. They are not patient clinical PHI, but remain personal data; production privacy review and database-access controls are required, or an encrypted-field plus keyed-lookup design must be implemented.
4. Patient/account IDs must be opaque pseudonymous tokens. Never use a person's name, email, national ID, date of birth or hospital MRN in patient_id, resource_id or object paths.
5. Database audit rows remain mutable. A production-only S3 Object Lock COMPLIANCE exporter is now implemented. It HMAC-pseudonymizes actor/resource identifiers, applies an allowlist to detail fields, writes SSE-KMS encrypted JSONL versions and verifies retention and SHA-256 on read-back. The exporter is not automatically scheduled; the owner must provision a separate Object Lock bucket, workload IAM role, KMS key, secure checkpoint and monitored scheduler. No live WORM export has been verified yet.
6. Production configuration enforces PostgreSQL `sslmode=verify-full`, `rediss://` for Redis/Celery and HTTPS for S3; the application is intended to sit behind a TLS-terminating reverse proxy/firewall. Actual ingress certificates, proxy trust list, host allowlists, network segmentation, host hardening, WAF policy and workload IAM still require verification in the target deployment.
7. Backups and exports need independent encryption/recovery evidence. Preserve historical keys until encrypted backups, exports and restored copies are successfully verified.
8. Operational demonstration with representative users is not evidenced by CI. Research-site use, usability, prospective workflows and clinical validation remain external evidence requirements.
9. Clinical response, CRS, ICANS and ICAHT validity is not established by this security work. v2 remains research-only; do not use it for treatment or patient management.

## 6. Acceptance rule

Treat automated Stage 9 controls as passed only when the latest branch commit has successful Lint, all Unit Tests, all Security workflow jobs, data/provenance checks, real-cohort research evaluation, TRL harness and full Docker Compose staging smoke. A separate independent security and deployment assessment is required before storing identifiable PHI or using the system operationally.

## Stage 16 security engineering additions

- Production S3 access omits static access-key parameters and uses the AWS SDK default workload-identity chain. Startup configuration rejects static AWS access-key/secret/session-token environment variables.
- Production requires the audit WORM destination, region, customer-managed KMS key ARN, high-entropy HMAC key and an approved retention period.
- The WORM exporter checks versioning and Object Lock before writing, uses per-object COMPLIANCE retention and SSE-KMS, and verifies the object version, KMS key identity, retention and SHA-256 after upload.
- Export batches contain no raw actor/resource references. The source database remains mutable and the exporter is an external scheduled process; live bucket/role/key provisioning and schedule evidence remain release gates.

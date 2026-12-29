# CellForge Security Controls — Stage 9

> **Historical snapshot notice (2026-12-29):** this document describes a previous authentication-enabled implementation. In the current dashboard-only branch, user accounts, login, JWT sessions, RBAC, and the associated user model have been removed. The current API is unauthenticated and is suitable only for isolated research/test use. Do not treat the account-authentication claims below as current.

Assessment scope: application repository, API controls, Python dependency environment, Docker Compose staging topology, and automated CI checks.

This document distinguishes verified automated controls from controls that still require deployment-specific or independent evidence. A green CI run is not a guarantee of zero vulnerabilities and is not a substitute for an independent penetration test.

## Controls implemented

| Area | Implemented control | Evidence |
|---|---|---|
| Python dependencies | Audit the exact resolved runtime + development dependency environment with `pip-audit --strict`; fail CI on known vulnerabilities | Security workflow artifact `cellforge-dependency-audit` |
| Static application checks | Bandit scan at medium/high severity | Security workflow |
| Secret exposure | Gitleaks scans repository history on pull requests | Security workflow |
| Access control | Database-backed role is authoritative; JWT role claims are ignored; inactive accounts are rejected; privileged endpoints use role dependencies | RBAC, API hardening and staging E2E tests |
| Passwords | Versioned PBKDF2-HMAC-SHA256 with 600,000 iterations; legacy 120,000 hashes are verified and upgraded at successful login | Security unit tests |
| JWT | HS256 only; required subject, issued-at and expiry; staging/production token lifetime is limited to 60 minutes | Security unit tests and settings tests |
| Request limits | Redis atomic fixed-window counter shared across replicas: login/register 10/minute, batch 10/minute, metrics 60/minute, other API routes 120/minute | Unit tests and staging E2E |
| Fail closed | Staging/production startup and request handling fail closed if Redis request protection is unavailable | Redis outage tests and staging checks |
| Request and error handling | 1 MiB maximum body enforced at the ASGI boundary for Content-Length and streamed bodies; generic 500 response; validation errors omit submitted input; server logs omit raw exception strings and traceback locals; patient/research API and metrics responses use `Cache-Control: no-store, private` and `Vary: Authorization` | ASGI request-size, API hardening and middleware tests |
| Audit | Successful and failed login, patient and research operations recorded; audit detail allowlist drops arbitrary PII/secrets; audit read endpoint requires administrator-level access | Audit and staging E2E tests |
| Deployment defaults | Production/staging reject default app, DB, Redis and S3 credentials, disabled auth/audit, local storage, debug mode, or long-lived tokens | Settings regression tests |
| Local infrastructure | Compose service ports bind to loopback; Redis requires authentication; DB and object-store passwords have no weak Compose fallback | Compose staging smoke test |
| PHI at rest | AES-256-GCM for protected DB columns and JSON objects. Development/staging may use a versioned static keyring; production requires per-value DEKs from AWS KMS, with wrapped DEK, 96-bit nonce, key ARN and ciphertext stored in a versioned envelope. Full application context is AES-GCM AAD; only a SHA-256 context digest is sent as KMS encryption context. | Static and mocked-KMS envelope tests, KMS metadata/rotation/permission checks, startup guard and staging raw-DB/S3 verification |
| Key rotation | Production KMS automatic rotation is required and checked at startup; static-to-KMS rewrap supports a temporary read-only legacy keyring. Database/object-store rotation utility supports dry-run and apply with recoverable-backup confirmation. | KMS rotation regression tests, legacy-envelope tests and rewrap utilities |

See `docs/THREAT_MODEL_STAGE_9.md` for the asset inventory, trust boundaries, threat scenarios, mitigations and residual risks.

## Required deployment procedure

1. Generate unique high-entropy values for `SECRET_KEY`, `BOOTSTRAP_ADMIN_TOKEN`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, and `MINIO_ROOT_PASSWORD`. Do not reuse the development values in `.env.example`.
2. For development/controlled staging, generate an independent 32-byte AES key and inject it through `PHI_ENCRYPTION_KEYS_JSON`. For production, set `PHI_ENCRYPTION_ENABLED=true`, `PHI_ENCRYPTION_PROVIDER=aws_kms`, a full customer-managed KMS key ARN and matching region. Use the deployment workload identity; do not inject static AWS credentials.
3. Inject deployment secrets from the deployment platform's secret store/environment injection. Do not commit `.env`; it is ignored by Git. Restrict access to CI secrets and deployment variables.
4. Set `APP_ENV=staging` or `production`, `AUTH_REQUIRED=true`, `DEBUG=false`, `AUDIT_LOG_ENABLED=true`, and use authenticated Redis and S3-compatible storage.
5. For an existing database, take a recoverable backup, keep the full historical keyring available, then run `alembic upgrade head` with PHI encryption enabled; migration `003_phi_encryption` converts and encrypts existing clinical columns. For existing JSON objects, enable bucket versioning or take an immutable snapshot, run `python scripts/migrate_phi_storage_objects.py` (dry-run), inspect counts, then run with `--apply --confirm-recoverable-backup` only after a recoverable snapshot or bucket versioning is verified. The app rejects plaintext protected values after encryption is enabled.
6. For static-to-KMS migration, temporarily place old static key material only in `PHI_ENCRYPTION_LEGACY_KEYS_JSON` (read-only in KMS mode), run `python scripts/rotate_phi_encryption.py` and the object migration utility in dry-run mode, then apply only after confirming a recoverable database snapshot and S3 versioning/backup. Keep legacy keys until all old ciphertexts in active stores, replicas, backups and exports have been migrated or expired. For routine KMS backing-key rotation, use AWS KMS automatic rotation; the key ARN remains stable and existing wrapped DEKs remain decryptable by KMS.
7. Keep Redis reachable only from the app/worker network. Keep the Compose-published service ports bound to loopback; expose the API only through a TLS-terminating reverse proxy/firewall with a trusted proxy configuration.
8. Rotate each credential on personnel changes, suspected exposure, and the organization's scheduled rotation interval. After rotation, restart dependent services and run health, authentication, RBAC, audit, rate-limit and storage smoke checks.
9. Review dependency-audit and Gitleaks artifacts on every pull request. Patch or explicitly triage findings; do not suppress a finding merely to turn CI green.

## Explicit limitations — not certified as complete by Stage 9 CI

- **Live AWS KMS custody has not been independently verified.** Production code now requires AWS KMS envelope mode, checks a customer-managed symmetric key, automatic rotation and GenerateDataKey/Decrypt permissions at startup, and uses the SDK default workload-identity chain. CI exercises this through a deterministic mock; no real cloud account, customer-managed key, workload role or IAM policy has been supplied or tested. Production remains blocked until the target deployment proves those controls.
- **Patient IDs and account identifiers remain lookup/index fields.** They must be pseudonymous opaque identifiers, never names, government IDs, dates of birth, email addresses or hospital record numbers. Direct identifiers must be tokenized upstream. These identifiers also appear in audit linkage fields; review the local data-protection policy before handling identifiable patient records.
- **User account PII is not application-encrypted.** User email and full name are stored as ordinary account fields for authentication/display. They are not patient clinical PHI, but remain personal data; apply strict database access controls and complete the applicable privacy review, or implement an encrypted-field plus keyed-lookup design before deployments requiring account-PII encryption.
- **Existing S3/local JSON objects require the separate migration utility.** Do not enable PHI encryption against a non-empty legacy object store until `scripts/migrate_phi_storage_objects.py` completes; keep versioning/backup enabled so rollback and recovery are possible.
- **Audit rows are database records, not tamper-evident/WORM records.** For regulated operation, export to a separately administered immutable log sink and prove retention, access separation, clock integrity and restore procedures.
- **No independent third-party penetration test has been performed by this CI.** Static analysis, dependency scanning, adversarial unit tests and staging black-box tests do not establish the absence of exploitable vulnerabilities. Commission an independent scoped test before production/PHI use.
- **No complete TLS, network segmentation, host hardening, backup/restore or disaster-recovery assessment is implied by these repository tests.** Verify those on the actual deployment environment. Backups and exports must be encrypted and restore-tested with the required historical keyring.
- Rate-limit client identification uses the direct peer address by default. `X-Forwarded-For` is considered only when the immediate peer belongs to an explicitly configured `TRUSTED_PROXY_IPS` CIDR; forwarded chains are resolved right-to-left and invalid chains fall back to the direct peer. The reverse proxy must overwrite or safely append the header. Do not configure broad or internet-routable trust networks.

## Latest verified repository evidence

**Verified commit:** `30787affeba8d563b25208039b8d233979f9ecc4` (2026-12-17).

- Main CI run `50043785304`: all 6 jobs succeeded — Lint, 109 Unit Tests, TRL-5 software validation harness, research-only independent public cohort evaluation, data leakage/provenance audit, and Docker build/full Compose staging.
- Staging E2E emitted explicit passes for admin/viewer RBAC and audit/rate-limit checks; raw PostgreSQL clinical fields and S3 objects were AES-GCM envelopes; authenticated object decryption succeeded; the v2 API remained research-only and clinical use was blocked.
- Security run `50043785338`: all 4 jobs succeeded — 66 dedicated security regression tests, Gitleaks history scan, Bandit, and dependency audit.
- Dependency audit checked 97 resolved installed distributions and found **0 known vulnerabilities**.
- Gitleaks SARIF contained **0 findings**.
- Bandit JSON contained **0 findings**. The report records 2 skipped tests/checks; those are not counted as positive findings and should be reviewed if coverage or policy changes.
- Populated legacy-database migration test verifies existing plaintext records in Patient, CAR design, Simulation, Protocol and BatchJob tables are encrypted by migration 003; all values are authenticated/decryptable and the plaintext `vector_type` server default is removed.
- Dedicated tests also verify key rotation, context tampering, ORM encrypted columns, scoped/idempotent object migration, 1 MiB request body limit, trusted proxy chain parsing, metrics rate limiting and no-store API responses.

These results establish **automated repository and ephemeral staging controls for this exact commit**. They do not establish clinical validity, production security certification or the absence of all vulnerabilities.

## Release decision

Stage 9 automated repository controls can be considered passed only for a specific commit after all Security workflow jobs and the full CI/staging smoke tests complete successfully. Production use involving PHI remains blocked until the explicit limitations above are addressed and independently evidenced.


## Follow-up hardening — authenticated dashboard and session revocation

The researcher console now serves its CSS and JavaScript as same-origin static assets rather than inline blocks. Dashboard responses receive a strict Content-Security-Policy with same-origin script/style/connect defaults, no objects, no framing and no inline allowances. The API does not receive this dashboard-only policy.

Bearer access tokens carry an account token-version claim. The active database user has a matching `token_version` field (migration `004_auth_token_version`). Authenticated `POST /auth/logout` increments the account version and writes a logout audit event; subsequent requests using any previously issued token for that account are rejected with HTTP 401. This is account-wide revocation: other sessions for the same account are also invalidated.

Regression coverage was added for CSP headers, revoked/current token versions, logout version increments and external dashboard assets. CI checks the external JavaScript syntax.

**Verification caveat:** the above code has been committed to the hardening branch, but the CI and Security workflows for the branch's latest commit must pass before this follow-up is considered verified. This is not a third-party penetration test or a production security certification.

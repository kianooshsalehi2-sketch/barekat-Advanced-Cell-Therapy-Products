# CellForge Security Controls — Stage 9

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
| Request limits | Redis atomic fixed-window counter shared across replicas: login/register 10/minute, batch 10/minute, other API routes 120/minute | Unit tests and staging E2E |
| Fail closed | Staging/production startup and request handling fail closed if Redis request protection is unavailable | Redis outage tests and staging checks |
| Error handling | Generic 500 response; validation errors omit submitted input; server logs omit raw exception strings and traceback locals | API hardening tests |
| Audit | Successful and failed login, patient and research operations recorded; audit detail allowlist drops arbitrary PII/secrets; audit read endpoint requires administrator-level access | Audit and staging E2E tests |
| Deployment defaults | Production/staging reject default app, DB, Redis and S3 credentials, disabled auth/audit, local storage, debug mode, or long-lived tokens | Settings regression tests |
| Local infrastructure | Compose service ports bind to loopback; Redis requires authentication; DB and object-store passwords have no weak Compose fallback | Compose staging smoke test |

## Required deployment procedure

1. Generate unique high-entropy values for `SECRET_KEY`, `BOOTSTRAP_ADMIN_TOKEN`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, and `MINIO_ROOT_PASSWORD`. Do not reuse the development values in `.env.example`.
2. Inject deployment secrets from the deployment platform's secret store/environment injection. Do not commit `.env`; it is ignored by Git. Restrict access to CI secrets and deployment variables.
3. Set `APP_ENV=staging` or `production`, `AUTH_REQUIRED=true`, `DEBUG=false`, `AUDIT_LOG_ENABLED=true`, and use authenticated Redis and S3-compatible storage.
4. Keep Redis reachable only from the app/worker network. Keep the Compose-published service ports bound to loopback; expose the API only through a TLS-terminating reverse proxy/firewall with a trusted proxy configuration.
5. Rotate each credential on personnel changes, suspected exposure, and the organization's scheduled rotation interval. After rotation, restart dependent services and run health, authentication, RBAC, audit, rate-limit and storage smoke checks.
6. Review dependency-audit and Gitleaks artifacts on every pull request. Patch or explicitly triage findings; do not suppress a finding merely to turn CI green.

## Explicit limitations — not certified as complete by Stage 9 CI

- **Application-layer PHI encryption is not implemented.** `PHI_ENCRYPTION_ENABLED` remains false by default; patient profiles currently use the configured storage backend without application-level envelope encryption. Before storing real PHI, implement and validate encryption at rest (including database fields, object storage, backups and exports), key management, rotation and recovery. Storage-provider encryption alone must be separately configured and verified.
- **No external secrets vault/KMS integration is wired into the application.** Deployment environment injection is supported and required credentials are validated, but centralized secret issuance, access policy, rotation automation and revocation must be supplied by the deployment platform.
- **Audit rows are database records, not tamper-evident/WORM records.** For regulated operation, export to a separately administered immutable log sink and prove retention, access separation, clock integrity and restore procedures.
- **No independent third-party penetration test has been performed by this CI.** Static analysis, dependency scanning, adversarial unit tests and staging black-box tests do not establish the absence of exploitable vulnerabilities. Commission an independent scoped test before production/PHI use.
- **No complete TLS, network segmentation, host hardening, backup/restore, disaster recovery or production key-management assessment is implied by these repository tests.** Verify those on the actual deployment environment.
- Rate-limit client identification uses the direct peer address and intentionally does not trust arbitrary `X-Forwarded-For`. Configure a known trusted reverse proxy and a verified client-IP forwarding strategy before placing the API behind a proxy; do not enable blanket trust of client-supplied forwarding headers.

## Release decision

Stage 9 automated repository controls can be considered passed only for a specific commit after all Security workflow jobs and the full CI/staging smoke tests complete successfully. Production use involving PHI remains blocked until the explicit limitations above are addressed and independently evidenced.

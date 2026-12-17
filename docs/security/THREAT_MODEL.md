# CellForge research-environment threat model

**Revision:** 1.0 — 2026-12-17  
**Scope:** research-only controlled environment; public/de-identified cohort data and synthetic identifiers only. Live PHI is prohibited.

## Assets
- Research cohort files, manifests, provenance and candidate model artefacts.
- Synthetic patient-like profiles and CAR design/simulation outputs.
- User credentials, JWTs, bootstrap secrets, API tokens and object-store credentials.
- Workspace/project ownership, database records, audit events and object-store objects.
- CI workflow credentials, build artifacts and release provenance.

## Trust boundaries
1. Browser to same-origin API (bearer token boundary).
2. API to PostgreSQL (structured research/application data).
3. API/worker to Redis/Celery (task payload and result boundary).
4. API/worker to MinIO/S3 (object key and binary payload boundary).
5. CI runner to external public-data sources and GitHub artifact storage.
6. Research user/project to administrator/operator privileges.

## STRIDE threat register

| Threat | Example | Existing controls | Required verification / residual risk |
|---|---|---|---|
| Spoofing | stolen JWT, bootstrap token reuse | versioned password hashing, JWT auth, account deactivation checks, privileged bootstrap path | secret-manager integration, token lifetime review, MFA/SSO in target environment |
| Tampering | project ID substitution, object-key traversal, altered cohort files | project ownership guard, scoped object keys, path validation, SHA-256 manifests, audit events | immutable audit sink, signed provenance bundle, independent authorization review |
| Repudiation | user disputes read/write or model run | project-scoped audit create/read events | append-only remote audit storage, retention and time-sync checks |
| Information disclosure | accidental patient-row exposure, logs contain secrets, bucket/public object exposure | aggregate-only validation API, no-store API headers, public catalog allow-list, no patient-level prediction endpoint | automated log/secret scan, bucket policy review, TLS and at-rest encryption; PHI use remains blocked |
| Denial of service | API request floods, repeated login attempts, worker backlog | Redis-backed rate limits, timeouts, worker limits, health checks | target-load test, queue back-pressure, resource quotas and alerting |
| Elevation of privilege | viewer accessing another project or admin controls | server-side RBAC, owner-scoped workspaces/projects, negative tests | independent authenticated penetration test and review of all new routes |

## Security invariants
- Do not ingest direct identifiers or live PHI in the current product scope.
- Do not trust UI-only role gating; server-side project/RBAC checks are authoritative.
- Do not return patient-level predictions from aggregate research endpoints.
- Do not allow candidate or heuristic models to be promoted automatically.
- Do not silently fall back to local storage in staging/production.
- Do not use CI artifact upload or generated files to mutate protected source branches.
- Any security incident must preserve evidence, restrict access, rotate potentially exposed credentials and document recovery.

## Residual blockers
Application-layer PHI encryption/key management, managed secrets, immutable remote audit retention, target TLS/backup encryption verification, independent authenticated penetration testing and an exercised incident-response process remain unverified. No PHI-bearing staging or production deployment is authorized.

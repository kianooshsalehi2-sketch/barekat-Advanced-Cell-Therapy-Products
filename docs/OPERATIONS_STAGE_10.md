# CellForge Operations & Deployment — Stage 10

## Scope and release posture

This runbook documents the repository-level operational baseline and its smoke tests. The Docker Compose topology is a self-contained research/staging setup, not a certified hospital production deployment. Model v2 remains research-only; readiness must not be interpreted as clinical validation.

## Health checks

- Liveness: `GET /api/v1/health/live` confirms the API process responds. It is intentionally lightweight and does not imply dependencies are ready.
- Readiness: `GET /api/v1/health/ready` evaluates database connectivity, response-model availability/governance and object-storage availability. In staging, the research-only model is allowed to be ready; in production, the model must satisfy the production governance gate.
- Compose includes API liveness, PostgreSQL `pg_isready`, Redis authenticated `PING`, and Celery worker control-plane health checks. Restart policy is `unless-stopped` for long-running services.

## Logging

- Application logs are structured with structlog; Compose sets `LOG_JSON=true`.
- Compose's `json-file` driver rotates each long-running service's logs at 10 MiB per file, retaining three files.
- API error responses are sanitized; application exception events intentionally log route, method and exception type rather than exception text or traceback locals.
- Operators must avoid logging patient identifiers, credentials, encryption keys, request bodies or clinical payloads.
- Inspect logs: `docker compose -f docker-compose.yml -f docker-compose.staging.yml logs --tail=200 api worker postgres redis minio`.

## Monitoring

- API metrics endpoint `/metrics` is enabled by configuration and has no account-based authorization in the current dashboard-only iteration; keep it bound to the isolated research environment and do not expose it publicly.
- Built-in health endpoints are service probes, not a complete alerting system.
- A deployment owner must configure external alerting for readiness/liveness failures, elevated 5xx/latency, worker queue backlog, database/Redis/object-storage availability, disk/volume capacity, log-volume growth, backup failures, certificate expiry, and security findings. This repository does not provision an external metrics collector, dashboard, or pager.

## Environment configuration and secrets

- Compose reads environment variables from an untracked `.env`; never commit it. The committed `.env.example` is illustrative only and must not be used as a deployment secret source.
- Staging/production settings fail closed for insecure defaults and require audit, PHI encryption, high-entropy infrastructure credentials, versioned AES keyring, authenticated Redis, and S3-compatible object storage. The dashboard itself currently has no user-account authentication.
- For a real deployment, inject secrets from the platform's secret manager; do not store them in image layers, Compose source, logs, or CI artifacts.
- Set `APP_ENV`, `DEBUG=false`, `AUDIT_LOG_ENABLED=true`, `PHI_ENCRYPTION_ENABLED=true`, and the documented infrastructure secret/key variables. Account-authentication variables are not part of the current application configuration.
- Compose ports bind to loopback by default. Public traffic must pass through a properly configured TLS reverse proxy/firewall with explicitly trusted proxy CIDRs.

## Compose start, inspect, and recovery

Validate config (without printing resolved secrets to shared logs):
```bash
docker compose -f docker-compose.yml -f docker-compose.staging.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.staging.yml ps
```

The CI staging smoke script builds and starts the PostgreSQL, Redis, MinIO, API and worker stack, prepares the schema, checks readiness, exercises public research-only API/storage behavior, then executes API, PostgreSQL and worker restart-recovery probes:
```bash
bash scripts/staging_smoke_test.sh
```

The recovery probe is also callable against a prepared running staging stack:
```bash
bash scripts/operational_recovery_check.sh
```

The script verifies API readiness after API and PostgreSQL restarts and verifies Celery worker ping after worker restart. It emits `OPERATIONAL RECOVERY PASS` only after the corresponding probe succeeds. This test is intentionally ephemeral and does not substitute for backup restoration or disaster-recovery exercises.

## Recovery, backup, and disaster recovery gates

- Compose volumes preserve PostgreSQL, Redis and MinIO state across ordinary container recreation; this is not backup evidence.
- Before schema/data migration, encryption migration or key rotation, create and verify a recoverable encrypted backup/snapshot and preserve the historical encryption keyring.
- Independently test restoration into an isolated environment, including database data, object-store versions, encryption keys, configuration and application compatibility.
- Document RPO/RTO, backup retention, restore owner, access separation, and disaster recovery exercise results for the actual host/cloud environment.
- Host hardening, TLS certificates, network segmentation, cloud IAM, KMS/HSM custody, immutable audit sink, monitoring alert delivery and restore drills remain deployment-specific evidence gates.

## Acceptance

Stage 10 repository-level acceptance requires: valid Compose configuration; all health checks green; bounded/rotated logs; environment secrets supplied without source-control exposure; full staging Compose E2E; and successful service restart-recovery probes. Production operational maturity additionally requires independently evidenced monitoring/alerting, TLS/network/host controls, managed key custody, and backup/restore/DR tests in the target environment.

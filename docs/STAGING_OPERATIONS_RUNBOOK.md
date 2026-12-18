# CellForge staging deployment and recovery runbook

**Scope:** isolated research-software staging only. This is not a production PHI deployment guide or clinical operating procedure.

## 1. Pre-deployment checklist

- Use an isolated host/project and a dedicated deployment secret store.
- Pin the source commit and built image digest; do not deploy an unreviewed branch head.
- Generate unique high-entropy values for application, bootstrap, PostgreSQL, Redis, and object-storage credentials.
- Configure PHI encryption and the appropriate key provider before importing any patient-linked content. Production mode requires the configured KMS-backed key path; mocked KMS in CI is not proof of live cloud key custody.
- Keep environment files, secrets, patient-linked files, model artifacts and backups out of Git.
- Use only synthetic or specifically authorized de-identified research data.
- Keep the system unavailable to public traffic until TLS termination, firewall rules, trusted proxy CIDRs, authentication, backup policy, and key custody are reviewed.

## 2. Start an isolated staging stack

The repository includes docker-compose and docker-compose staging configuration. Supply the variables required by the staging override through a protected environment or secret manager, then validate and start:

```bash
docker compose -f docker-compose.yml -f docker-compose.staging.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.staging.yml build api worker
docker compose -f docker-compose.yml -f docker-compose.staging.yml up -d postgres redis minio
docker compose -f docker-compose.yml -f docker-compose.staging.yml up --no-deps storage-init
docker compose -f docker-compose.yml -f docker-compose.staging.yml run --rm --no-deps api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.staging.yml up -d api worker
```

Check readiness and service state:

```bash
curl --fail http://127.0.0.1:8000/api/v1/health/ready
docker compose -f docker-compose.yml -f docker-compose.staging.yml ps --all
```

Never use the example credentials from the environment example file for a shared environment.

## 3. CI smoke and recovery checks

The repository has two separate checks:

- staging smoke test builds an ephemeral stack, generates temporary credentials, creates a temporary database/model/storage environment, executes authenticated end-to-end checks, restarts services, and removes its Compose volumes and temporary data when it exits. **Run only on a disposable isolated host. It is destructive to the Compose project volumes it controls.**
- operational recovery check restarts API, PostgreSQL, Redis, MinIO, and the Celery worker, then waits for service recovery. **Run only on a noncritical staging deployment after confirming that no active test workload depends on it.**
- backup/restore smoke check creates a temporary PostgreSQL custom-format dump, restores it into a separate temporary database, and compares row counts plus per-table SHA-256 fingerprints for the five core tables; it also records the custom-format dump size and SHA-256 digest. It also writes, reads, and deletes a synthetic S3 object. The temporary dump, restore database and probe object are removed at exit. **Run only on the disposable staging stack.**

The CI workflow also writes a redacted machine-readable report to `artifacts/recovery/recovery-evidence.json` using `scripts/summarize_recovery_evidence.py`. It records the exact commit, source-log SHA-256, pass/fail/incomplete status for the staging, service-recovery, backup/restore and local-security checks, and SHA-256 fingerprints for the five core PostgreSQL tables and the backup-dump size/digest. Missing markers or missing table fingerprints cannot produce a passing result. Raw logs are kept as a separate CI artifact; the JSON report does not copy their contents.

The report explicitly marks owner-controlled restores, off-site database/object-store restores and approved RPO/RTO as unverified. A passing ephemeral report is not evidence that these external gates have been completed.

Capture the exact commit, command output, timestamps, and container diagnostics. Do not run these commands against a production system or any environment containing live patient data.

## 4. Backup and restore controls

Before storing any approved patient-linked dataset:
1. Define database snapshot frequency, object-store versioning/snapshot policy, retention, encryption, key custody, backup access separation, and retention.
2. Record recovery point objective (RPO) and recovery time objective (RTO) approved by the system owner.
3. Take a consistent PostgreSQL backup and an object-store backup/versioned snapshot using the deployment platform's supported mechanisms.
4. Keep the historical encryption key versions needed to decrypt backups; never delete old keys until all active data, replicas, backups and exports have been migrated or expired.
5. Restore database and object-store backups into a separate isolated recovery environment. Verify migration state, row counts, object counts, representative encrypted object reads, audit integrity, and API readiness.
6. Record measured RPO/RTO, checksums, restore operator, independent reviewer and evidence references.

The automated staging smoke now verifies a temporary PostgreSQL backup/restore round-trip with row fingerprints and a synthetic S3-compatible object round-trip. It does not prove a full point-in-time recovery from a retained backup, object-store bucket snapshot/version restore, off-site backup integrity, or business-continuity RPO/RTO. Those must be executed and documented in the target environment.

## 5. Rollback

- Stop new writes and isolate the affected deployment.
- Preserve logs, audit records, backup references and the deployed image digest.
- Roll back only to a previously tested image/schema combination.
- Do not roll back an encryption migration without a verified database/object backup and a compatible historical keyring.
- Restore into a clean recovery environment first; verify the data and access controls before reconnecting users.
- Record incident timeline, affected versions, data integrity checks, and owner sign-off.

## 6. Monitoring and operational checks

At minimum monitor API readiness, PostgreSQL health, Redis connectivity, object-storage availability, worker liveness, request failures, queue depth, latency, disk usage, backup completion, and encryption-key availability. Alert on failed backups, unexpected authentication failures, role changes, storage/decryption errors, and repeated readiness failures.

## 7. Current evidence and limitations

- Repository CI includes Docker image build and an ephemeral multi-service Compose staging smoke.
- operational recovery script exercises API, PostgreSQL, Redis, MinIO and Celery restart recovery.
- PHI at-rest checks verify encrypted database/object payloads and authenticated reads in ephemeral staging.
- Live KMS/KMS permissions, host hardening, network segmentation, TLS termination, independent backup restore, production monitoring, and approved RPO/RTO have not been independently verified here.
- No long-lived partner-site/hospital staging environment is deployed by this repository workflow.

Do not mark production deployment, disaster recovery or live key custody complete based only on GitHub Actions.

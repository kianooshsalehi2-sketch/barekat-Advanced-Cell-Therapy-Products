# Backup and restore operations

## Staging restore proof

`python scripts/backup_restore_e2e.py` runs against an already-running isolated staging Compose stack. It:

- Requires `BACKUP_ENCRYPTION_KEY_B64` to decode to a 32-byte AES key.
- Creates a PostgreSQL custom-format dump and encrypts the dump with AES-256-GCM before writing it to a temporary directory.
- Restores the encrypted dump into a temporary database and compares row counts for patient, access-control, design, simulation, protocol, job, user, and audit tables.
- Copies each MinIO object through an AES-256-GCM encrypted temporary backup file, restores it into a temporary bucket, and verifies SHA-256 content equality.
- Deletes the temporary database, bucket, and local encrypted backup files when the check completes.

`scripts/staging_smoke_test.sh` generates an ephemeral backup key for this test and runs the check after patient and therapy records have been created. This validates the staging export/restore code path, not long-term Production backup retention.

## Production requirements

Production must use a separate backup identity and a separate KMS-managed backup-encryption key. Do not reuse the PHI data-encryption key or the application database credentials. Schedule automated database and object-store backups to a separate account or immutable backup destination, retain multiple recovery points, monitor job freshness and failures, and alert on missed backup windows.

Production readiness requires a witnessed restore exercise into an isolated recovery environment, including database schema and row validation, object counts and hashes, application startup, and a documented recovery-time and recovery-point objective. The staging smoke test is not a substitute for that operational evidence.

`operational_recovery_check.sh` is a service restart/readiness check; it is not itself a backup restore.
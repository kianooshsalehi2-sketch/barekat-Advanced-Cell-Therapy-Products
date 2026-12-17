# Audit log integrity

## Database append-only guard

Migration `006_audit_append_only` installs database triggers on PostgreSQL that reject `UPDATE`, `DELETE`, and `TRUNCATE` against `audit_logs`. SQLite receives update/delete triggers for local tests. New audit rows remain insertable.

The staging smoke test attempts each blocked operation and verifies that the row remains present and a new row can still be inserted.

## What this does not guarantee

This is an append-only database control, not immutable WORM storage. A database superuser or sufficiently privileged DBA can disable or drop triggers, alter the table, or restore a modified database. The audit table is also stored in the same operational database as application data.

Before Production approval, stream audit events to a separately administered immutable destination, such as a properly configured S3 Object Lock bucket with retention/legal hold, or an external compliance log service. Use a dedicated writer identity, deny retention bypass to the application, verify versioning/Object Lock configuration, and periodically test that deletion and retention reduction are rejected. Preserve CloudTrail/admin control-plane evidence separately.
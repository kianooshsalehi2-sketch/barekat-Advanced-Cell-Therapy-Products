# PHI encryption and key-management deployment runbook

## Current safety status

CellForge currently stores patient-like identifiers and HLA/antigen values in database rows and object payloads without application-layer encryption. The current fail-closed guard is intentional. Do not submit live PHI, and do not enable staging or production.

## Required architecture

- AES-256-GCM authenticated encryption for patient identifiers, HLA/antigen values, model/therapy records, audit detail and patient-bearing object payloads.
- A per-field/object context string as AES-GCM additional authenticated data (AAD) to prevent ciphertext substitution between columns or objects.
- HMAC-SHA-256 blind indexes for the minimum equality-search use cases. Blind indexes are not reversible and remain sensitive; protect them as restricted metadata.
- Key ring stored outside the database in AWS Secrets Manager, with keys protected by KMS. Do not store production encryption keys or plaintext key-ring JSON in repository files or environment examples.
- Key identifiers in ciphertext envelopes so old keys remain available for decryption during a controlled rotation window.
- Patient-derived object-key components must use a keyed HMAC (not plain SHA-256) with a stable object-key HMAC context; retain the HMAC key while old object paths are referenced. Existing SHA-256 object names are encrypted in place by the migration script and are not rewritten during that migration.
- S3 SSE-KMS and TLS; Redis TLS; strong database and backup encryption; managed credentials; separation of duties.
- Strict no-plaintext fallback in staging/production.

## Migration procedure

1. Take a verified, immutable database and object-store backup. Record the backup hashes and restore test.
2. Provision a Secrets Manager key ring with an active 256-bit data key, retained prior keys for decryption, and an independent 256-bit HMAC key. Restrict key read to the application/migration role; restrict key administration/rotation to a separate operator role.
3. Run `alembic upgrade head` during a maintenance window. Revision 007 encrypts the declared patient, CAR-design, simulation, protocol, batch-result and audit-detail fields and creates blind indexes. It records the database migration checkpoint; no object-storage checkpoint is set yet.
4. Run `python scripts/migrate_phi_object_storage.py --dry-run` to count the eligible object families, then run `python scripts/migrate_phi_object_storage.py`. The utility encrypts profile, CAR-design, protocol and simulation JSON with object-key AAD, writes SSE-KMS, reads each object back, verifies authenticated decryption and canonical JSON equality, then records the object migration checkpoint.
5. Verify counts, encrypted envelope coverage, blind-index uniqueness, no legacy plaintext fields/objects, and cross-project isolation.
6. Rotate the active key. Verify new writes use the new key and old records remain decryptable using retained key IDs.
7. Restore the database and object store into an isolated recovery environment using the approved key-recovery process; verify authenticated decryption and sample checksums.
8. Obtain independent security review, data-protection review and operator sign-off. Only then consider enabling the PHI capability flag.

## Acceptance checklist

- [ ] All legacy database fields converted; no unencrypted legacy value remains.
- [ ] All patient-bearing objects migrated and read-back verified.
- [ ] Key material is not in Git, environment files, logs, database or artifacts.
- [ ] KMS and Secrets Manager policies separate key administration from application use.
- [ ] Key rotation and old-key decryption tested.
- [ ] Backup restore and disaster recovery tested with a recovered key ring.
- [ ] S3 SSE-KMS, HTTPS, Redis TLS, managed secrets and authenticated service identities are verified in the target environment.
- [ ] Independent authenticated penetration test and deployment review completed.
- [ ] All migration evidence is signed and bound to the exact code, data and key versions.

The staging/production API startup guard requires both the database and object-store checkpoints. It also checks that the Secrets Manager key ring is readable. The staging/production API startup guard requires both the database and object-store checkpoints. It also checks that the Secrets Manager key ring is readable. Never switch the production guard on only because tests pass in an isolated CI environment.

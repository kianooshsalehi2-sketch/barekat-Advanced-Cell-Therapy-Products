# PHI encryption and key-management deployment runbook

## Current safety status

Application-layer PHI encryption is implemented in the feature branch: AES-256-GCM envelopes with context-bound AAD, HMAC-SHA-256 blind indexes, encrypted SQLAlchemy field types, patient-bearing object-payload encryption and managed Secrets Manager key loading. The code is covered by unit and migration-tool tests.

**This is not yet a verified PHI-ready deployment.** No production/staging AWS KMS and Secrets Manager hierarchy has been provisioned and exercised, Alembic revision 007 and the object migration have not been run against the target environment, and key recovery/rotation and independent security review remain outstanding. Staging and production must remain blocked; do not submit live PHI.

## Implemented code controls

- AES-256-GCM authenticated encryption for patient identifiers, HLA/antigen values, model/therapy records, audit detail and patient-bearing object payloads.
- Per-field/object context strings as AES-GCM additional authenticated data (AAD) to prevent ciphertext substitution between columns or objects.
- HMAC-SHA-256 blind indexes for minimum equality-search use cases. Blind indexes are not reversible and remain sensitive; protect them as restricted metadata.
- Key-version identifiers in ciphertext envelopes; previous key versions must remain available for decryption during a controlled rotation window.
- Key-ring loading from AWS Secrets Manager in staging/production code paths. Inline key-ring JSON is limited to development/testing and must not be used for real health data.
- Encrypted batch identifiers before publishing Celery tasks.
- Patient-bearing JSON object payloads encrypted with object-key AAD; S3 writes use SSE-KMS when configured. The object migration retains existing opaque object keys and encrypts the payload in place; it does not rename/re-key object paths.
- Startup fail-closed checks for external key retrieval, S3 SSE-KMS, HTTPS, Redis/Celery TLS and verified database/object migration checkpoints.
- No plaintext fallback for encrypted ORM fields.

## Required target-environment migration and verification

1. Take a verified, immutable database and object-store backup. Record backup hashes and complete a restore test before any irreversible migration.
2. Provision a Secrets Manager key ring with an active 256-bit data key, retained prior keys for decryption, and an independent 256-bit HMAC key. Protect the secret with KMS. Restrict key read to the application/migration role; restrict key administration and rotation to a separate operator role.
3. Run `alembic upgrade head` during a maintenance window in an isolated staging copy. Revision 007 encrypts the declared patient, CAR-design, simulation, protocol, batch-result and audit-detail fields and creates blind indexes. It records the database migration checkpoint; the object-storage checkpoint remains unset.
4. Run `python scripts/migrate_phi_object_storage.py --dry-run` to count eligible object families and review the plan. Then run the migration against the backed-up staging copy. The utility encrypts profile, CAR-design, protocol and simulation JSON with object-key AAD, reads each object back, verifies authenticated decryption and canonical JSON equality, and records the object migration checkpoint only after all objects pass.
5. Verify source/target row and object counts, encrypted-envelope coverage, blind-index uniqueness, absence of legacy plaintext in declared fields/objects, and cross-project isolation. Investigate every excluded or unrecognized data path before considering the migration complete.
6. Test key rotation: new writes must use the new key ID, old records must remain decryptable using retained key IDs, and no old key may be retired while ciphertext or blind indexes still depend on it.
7. Restore the database and object store into an isolated recovery environment using the approved key-recovery process; verify authenticated decryption, row/object counts and sample checksums.
8. Obtain independent security review, data-protection review and operator sign-off. Only then may the PHI capability flag be considered for enablement.

## Acceptance checklist

- [ ] All legacy database fields converted; no unencrypted legacy value remains.
- [ ] All patient-bearing objects migrated and read-back verified.
- [ ] Key material is not in Git, environment files, logs, database or artifacts.
- [ ] KMS and Secrets Manager policies separate key administration from application use.
- [ ] Key rotation and old-key decryption tested in the target environment.
- [ ] Backup restore and disaster recovery tested with a recovered key ring.
- [ ] S3 SSE-KMS, HTTPS, Redis TLS, managed secrets and authenticated service identities are verified in the target environment.
- [ ] Independent authenticated penetration test and deployment review completed.
- [ ] All migration evidence is signed and bound to the exact code, data and key versions.

The staging/production API startup guard requires both database and object-store migration checkpoints and verifies that the Secrets Manager key ring is retrievable. Never enable the production guard merely because tests pass in an isolated CI environment.

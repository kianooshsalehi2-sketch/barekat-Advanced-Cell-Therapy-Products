# CellForge PHI encryption and managed key lifecycle

## Scope and security boundary

CellForge encrypts sensitive clinical/genomic payload fields before database or object-store persistence. The application uses per-value 256-bit data-encryption keys (DEKs), AES-256-GCM for authenticated encryption, and AWS KMS to wrap each DEK under a customer-managed symmetric KMS key. Only the wrapped DEK, nonce, version metadata and authenticated ciphertext are persisted. The plaintext DEK exists in application memory only for the duration of a crypto operation; Python cannot guarantee forensic zeroization of all immutable copies.

The `CFPHI1:` envelope format is versioned. Database encryption context binds a ciphertext to its exact table and column. Object-storage encryption context binds it to a SHA-256 digest of the object key (never the raw patient/object identifier). A mismatched context, invalid tag, unavailable KMS key, or plaintext value while encryption is enabled causes a hard failure; there is no plaintext fallback.

### Covered database fields

| Table | Encrypted columns |
|---|---|
| `patients` | `hla_profile_json`, `antigen_expression_json`, `best_target_antigen` |
| `car_designs` | `target_antigen`, `scfv_affinity`, `costimulatory_domains`, `design_json` |
| `simulations` | `response_probability`, `predicted_response`, `crs_grade`, `neurotoxicity_risk`, `efficacy_score`, `safety_score`, `longitudinal_json`, `explanation_json` |
| `production_protocols` | `vector_type`, `transduction_efficiency`, `target_cell_dose`, `protocol_json` |
| `batch_jobs` | `results_json` |
| `audit_logs` | `detail_json` (historical audit-event details may contain clinical output; event metadata remains queryable) |

Every file written through CellForge `StorageService` is encrypted when PHI encryption is enabled, including patient profiles, CAR designs, simulation outputs and protocol objects. Both local storage and S3-compatible storage use the same envelope format.

`patient_id`, design IDs, simulation IDs and object keys are not encrypted by the field-level design because they are relational/index identifiers. They MUST be opaque, randomly generated pseudonyms (UUID/ULID or equivalent) and MUST NOT contain names, email addresses, medical-record numbers, phone numbers, dates of birth, or other direct identifiers. This requirement must be enforced at the ingestion boundary and included in data-governance procedures. Audit logs retain only operational metadata and pseudonymous resource identifiers; they must never contain HLA, antigen expression, clinical outcomes, free-text notes or direct identifiers.

## Key management architecture

- Use an AWS KMS **customer-managed symmetric key** (`SYMMETRIC_DEFAULT`, `ENCRYPT_DECRYPT`) in the same AWS Region as the application.
- Enable automatic KMS key-material rotation. The application checks that the key is Enabled, customer-managed, symmetric, encrypt/decrypt-capable, and has rotation enabled before production startup.
- Use workload identity (EC2/ECS/EKS task role, IAM Roles Anywhere, or another short-lived identity mechanism). Do not place AWS access keys in `.env`, source code, container layers, CI logs or a developer laptop for production.
- Runtime least privilege: `kms:GenerateDataKey`, `kms:Decrypt`, `kms:DescribeKey`, `kms:GetKeyRotationStatus` on the single CellForge key. Migration identities need `kms:GenerateDataKey`; key-rewrap identities additionally need `kms:ReEncrypt*`. Scope policies to the exact key and, where practical, enforce the `kms:EncryptionContext:application=CellForge` condition. Never include a patient identifier or other sensitive value in KMS encryption context because it can appear in CloudTrail.
- Keep KMS administration separate from application runtime identity. Restrict key-policy changes, deletion scheduling and grants; alert on disable/delete/schedule-deletion, policy and grant changes, unusual decrypt volume, and denied KMS operations.
- Retain the KMS key and all historical key material for as long as any database backup, object backup, or ciphertext envelope may need it. A key deletion or disabling event can make CellForge data permanently unreadable.

### Rotation semantics

Automatic KMS rotation changes the backing key material for future wrapping operations while KMS retains prior material for decrypting older wrapped DEKs. It does not require the application to re-encrypt every data value. For a key replacement, alias migration or planned re-wrapping event, use the `ReEncrypt` operation to re-wrap the DEK ciphertext without exposing application plaintext. The helper `KmsEnvelopeCipher.rewrap_envelope` supports this; a full inventory-based rewrap job must be run and verified before retiring an old key. Do not schedule old-key deletion based only on the alias pointing to a new key.

## Rollout and migration sequence

1. Stop API/worker writes and take database plus object-store backups. Test restoration into an isolated environment. Do not proceed without a successful restore.
2. Provision the customer-managed KMS key, enable automatic rotation, configure IAM/key policies, test the workload identity, and record the key ARN/region outside the application repository.
3. Set `PHI_ENCRYPTION_ENABLED=true`, `PHI_KMS_KEY_ID=<key ARN or alias ARN>`, and `PHI_KMS_REGION=<region>` using the deployment secret/configuration manager.
4. Apply Alembic revision `003_phi_encryption_columns` to convert encrypted numeric columns to text. Revision 003 is intentionally non-reversible because ciphertext cannot be cast back to the original numeric types.
5. Run `python scripts/migrate_phi_encryption.py --confirm-backup` while writes remain stopped. The migration is idempotent and encrypts existing database values, local objects and S3 objects. Review its counts and run the encryption verification functions.
6. Start one application instance in production mode. Startup checks KMS key policy/state/rotation, scans every configured database PHI column for plaintext, and verifies storage objects. Any plaintext, unconfigured key, migration gap or KMS failure blocks startup.
7. Run read/write round-trip tests with non-production synthetic data, validate backup restore and access policies, then enable worker traffic. Keep a rollback plan that restores the pre-migration backup and original application image; do not downgrade revision 003.
8. Re-run Trivy, dependency audits, DAST, authorization tests and a scoped external penetration test. Record versions, image digests, scanner database timestamp, exceptions, remediation PRs and signed test evidence.

## Local development

Development retains `PHI_ENCRYPTION_ENABLED=false` by default and may use plaintext test fixtures. It is not a production security mode. Tests use a fake KMS client and synthetic data; they do not prove AWS IAM policies, KMS availability, key rotation settings, production network controls, or regulatory compliance.

Never use PHI or live patient data in the local development Compose stack. Production configuration remains fail-closed until a real KMS key and IAM role are configured and the production startup checks pass.

## Residual controls outside field-level encryption

Field-level encryption does not replace TLS in transit, encrypted database volumes/backups, encrypted S3 buckets and object versions, restrictive IAM, network segmentation, audit-log integrity/retention, secrets management, host hardening, incident response, data minimization, consent/legal basis, access reviews, recovery testing or independent penetration testing. Container images and CI artifacts must not contain `.env`, KMS credentials, real PHI or decrypted exports.

## Operational evidence required before Production

- Verified key ARN and Region; KMS metadata showing customer-managed symmetric key and automatic rotation enabled.
- IAM least-privilege policy and successful identity-based KMS access test.
- Database migration output, plaintext scan result, object inventory scan and successful encrypted read/write round trips.
- Successful backup restore and key-retention/recovery exercise.
- Fresh image CVE report and dependency SBOM/audit.
- DAST and internal security test evidence plus a signed report from an independent qualified penetration tester.

Without these real-cloud and operational artifacts, the feature is implemented in code but Production readiness is not established.

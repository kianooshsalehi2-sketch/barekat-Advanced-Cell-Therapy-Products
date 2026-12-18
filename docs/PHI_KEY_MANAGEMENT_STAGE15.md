# Production PHI key custody, rotation and access audit

**Status: application-level AWS KMS envelope-encryption adapter is implemented and CI-tested. Production AWS account, KMS key, workload identity, key policy and immutable audit destination have not been provisioned or verified. Do not treat this as proof of production key custody.**

## Current implementation (source-level facts)

- PHI values are encrypted with AES-256-GCM. The ciphertext envelope is versioned and binds the caller-supplied storage/column context as authenticated additional data (AAD).
- The provider selector is `PHI_ENCRYPTION_PROVIDER=static|aws_kms`. Staging may use the static development/test keyring. Production configuration rejects `static` and requires `aws_kms`.
- KMS mode uses AWS SDK's default credential provider chain (the deployment must supply a short-lived workload identity; static AWS access keys are not read from application settings).
- A fresh AES-256 256-bit DEK is requested from the configured customer-managed symmetric KMS key using `GenerateDataKey` for each encrypted value. The application encrypts with AES-256-GCM and stores the wrapped DEK with the ciphertext. Plaintext DEKs are held transiently in process memory; zeroization is best-effort because Python/runtime cryptographic libraries can make copies.
- KMS encryption context contains only the application, purpose and SHA-256 digest of the non-identifying column/object context. Raw patient identifiers and PHI are not placed in KMS encryption context.
- Startup validation checks that the configured ARN resolves exactly to an enabled customer-managed symmetric encrypt/decrypt key, automatic KMS rotation is enabled, and the runtime identity can call `GenerateDataKey` and `Decrypt`. API and Celery worker startup call this validation in staging/production. The PHI data-rewrap migration utility also validates the configured provider before applying a migration.
- KMS-mode decryption checks the configured key ARN and KMS encryption context before AES-GCM authentication. A legacy static-key map can be supplied as a decrypt-only migration keyring; new encryption in production uses KMS.
- The application audit trail is currently database-backed. It is not an immutable/WORM sink. Provider-level CloudTrail export, retention, alerting and cross-account log custody are not configured by this repository.

## Production deployment configuration

The following settings must be injected through the platform's secret/configuration manager; never commit their values:

| Setting | Requirement |
|---|---|
| `PHI_ENCRYPTION_ENABLED` | `true` |
| `PHI_ENCRYPTION_PROVIDER` | `aws_kms` in production |
| `PHI_KMS_KEY_ID` | Full customer-managed KMS key ARN, not an alias or key ID |
| `PHI_KMS_REGION` | Must match the region encoded in the key ARN |
| AWS credentials | Short-lived workload identity / role from the platform's default SDK credential chain; no static long-lived access keys |
| `PHI_ENCRYPTION_LEGACY_KEYS_JSON` | Optional, time-limited decrypt-only map used only while legacy `cfenc:v1` ciphertext remains |

**What is not yet known or provisioned:** production AWS account/tenant, region, KMS key ARN, KMS key policy, workload role ARN, private endpoint/network path, key administrator identities, HSM tier/assurance requirement, CloudTrail destination, retention period and WORM/Object-Lock policy. No real production KMS call or key-policy export has been supplied as deployment evidence.

## Key architecture and permissions

Use envelope encryption with a non-exportable customer-managed KMS key (KEK/CMK) and per-value AES-256 DEKs. The API and worker workload identity should receive only the required key-use permissions:

- `kms:DescribeKey` and `kms:GetKeyRotationStatus` for startup validation.
- `kms:GenerateDataKey` for new encrypted values.
- `kms:Decrypt` for reads and the startup permission probe.

Do **not** grant the application `kms:CreateKey`, `kms:PutKeyPolicy`, `kms:ScheduleKeyDeletion`, `kms:DisableKey` or key-administrator permissions. Separate KMS administrators, privacy/security operators, application operators and database administrators. Require MFA and two-person approval for policy changes, deletion scheduling and break-glass use. Use TLS and private service networking where supported. Staging and production must have separate keys and roles.

The startup probe confirms the application's runtime use permissions at that moment; it does not prove that the deployed IAM/key policy follows least privilege. Export and review the actual policy separately.

## Rotation, rewrap and recovery

Distinguish two rotation layers:

1. **AWS KMS backing-key material rotation:** enable provider-managed automatic rotation for the symmetric customer-managed KMS key. KMS keeps the logical key ARN stable and retains old backing material needed to decrypt ciphertext created before rotation. The current app startup validator fails closed when automatic rotation is disabled. Rotation interval and provider configuration must be confirmed from the actual key metadata; this code does not select or provision the account's rotation policy.
2. **DEK / CMK migration:** automatic KMS rotation does not rotate the application DEKs or change the configured KMS key ARN. For a planned CMK rollover or suspected compromise, create a new customer-managed KMS key, deploy the new ARN as write-active, dual-read only during the approved migration window, and rewrap every stored DEK (or re-encrypt values where the format requires it). Process database fields, S3 objects, queued/dead-lettered payloads and backups. Record counts, opaque object IDs and pre/post integrity hashes; do not log plaintext or identifiers.

For legacy `cfenc:v1` records, supply old static keys only through `PHI_ENCRYPTION_LEGACY_KEYS_JSON` as a decrypt-only bridge. Run the migration tool in dry-run first, migrate database and object-store records, verify every record decrypts with the new KMS envelope, restore a backup in isolation, then remove the legacy keyring only after backups and rollback windows expire.

Incident response: disable or restrict the compromised key/role, stop writes if integrity cannot be guaranteed, provision a replacement key, migrate/re-wrap, review all provider and application audit events, verify backups, and document approvals before revoking the old key. Key disablement/deletion must never precede confirmed rewrap and restore completion.

## Access-audit design and current gap

**Provider-level evidence required:** enable AWS CloudTrail management and KMS cryptographic events, including `GenerateDataKey`, `Decrypt`, `DescribeKey`, rotation status, key policy edits, disablement and deletion scheduling. Deliver logs to a separately administered encrypted S3 bucket/account with log-file validation and Object Lock/WORM retention. Configure alerting for unusual decrypt volume, denied operations, policy changes, administrative activity and use of production keys from non-production identities.

**Application-level evidence required:** retain actor/workload identity, operation, resource class, environment/tenant pseudonym, KMS key ID, correlation ID, decision/result and timestamp. Never log plaintext PHI, DEKs, bearer tokens or direct patient identifiers. Forward the event stream to a separately administered immutable destination.

**Current verified status:** application audit events are database-backed, and the code uses KMS at the cryptographic API boundary when selected. CloudTrail-to-WORM integration, retention, alerts, SIEM reconciliation and immutable application-audit export are not implemented or verified in this repository.

## Release gates still open

| Gate | Current evidence | Production acceptance |
|---|---|---|
| AWS KMS adapter and per-value DEK envelope | Implemented; fake-KMS unit tests and CI checks | Live encrypt/decrypt using production workload identity |
| Production tenant/key provisioned | Not provided | Account, region, full key ARN, owner and key policy exported |
| Key state and automatic rotation | Runtime validation implemented; no production key evidence | Live KMS metadata and rotation status captured |
| Least-privilege workload identity | SDK default credential chain supported; live role not supplied | IAM/key policy review plus allow/deny tests |
| Key/DEK rotation and rewrap | Legacy decrypt-only support and migration guard implemented | Complete DB/S3 migration, hash checks, backup restore and revoke drill |
| Provider access audit | Not configured | CloudTrail KMS events delivered to protected immutable log storage |
| Immutable application audit | Application DB audit only | Application events exported to independent WORM sink |
| Independent assurance | Internal automated pentest only | External KMS policy review and independent penetration test |

**Decision:** KMS adapter implementation is present; production PHI key management is **not complete** until the account/key/role are live, live encryption/decryption and rotation/recovery are demonstrated, and provider/application audit logs are retained immutably.

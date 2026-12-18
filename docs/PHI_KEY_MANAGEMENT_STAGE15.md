# Production PHI key custody, rotation and access audit

**Status: design specification only — no production KMS/HSM provider is connected or verified.**

## Current implementation (verified in source)

- PHI field/object encryption uses AES-256-GCM and a versioned ciphertext envelope.
- The application loads a JSON keyring from `PHI_ENCRYPTION_KEYS_JSON` and selects the write key with `PHI_ENCRYPTION_ACTIVE_KEY_ID`.
- Staging/production settings fail closed if PHI encryption is disabled, the keyring is empty, the active key ID is absent, or keys are not 32-byte values.
- The application supports old key IDs for decryption while new encryption uses the active key ID.
- This is environment-injected application key custody. It is **not** KMS-backed, HSM-backed, cloud-vault-backed, or evidence of hardware key protection.
- Application access/audit events are stored in the application database. The current database audit table is not an immutable/WORM audit sink.

## Required production architecture (provider-neutral)

The deployment owner must select a managed KMS/HSM or equivalent enterprise key vault before production. No provider, region, account, HSM tier, key alias, assurance certification, or service identity has been selected in this repository; none is claimed here.

1. Create a non-exportable KEK/CMK in the selected KMS/HSM. Use envelope encryption: generate a fresh DEK for each encrypted record/object or bounded data unit, encrypt PHI with AES-256-GCM, then wrap the DEK with the KMS KEK. Persist the ciphertext, wrapped DEK, KEK version/key ID, algorithm, nonce, and authenticated-encryption context together.
2. Use workload identity (for example, the platform's managed workload identity) for the API/worker. Grant only the encrypt/decrypt and unwrap operations required by the service. Separate key administrators from application operators and database administrators. Do not mount raw KEKs or long-lived KMS credentials into containers.
3. Put non-identifying object/record context in AEAD additional authenticated data and KMS encryption context. Never include a patient name, email, MRN, date of birth, or other direct identifier in KMS context, logs, metrics, or key aliases.
4. Require TLS to KMS, object storage, Redis and the production database. Deny unauthenticated, cross-environment and cross-tenant key use. Keep the staging key hierarchy separate from production.

## Rotation procedure

1. A key custodian provisions the next KEK version in KMS/HSM and assigns a new opaque key ID. The key must be active in the KMS before application rollout.
2. Deploy the new key ID as the write-active version. New encryption uses only that version; reads continue to accept approved prior versions.
3. Rewrap stored DEKs from the old KEK to the new KEK (or re-encrypt records where the format requires it). Process database rows, S3 objects, queued/dead-lettered payloads, and backups. Record progress by object/record counts and opaque identifiers only.
4. Verify decryptability and integrity with a sampled and then complete verification pass. Restore a backup in an isolated environment and prove that the currently active and retained decrypt-only keys can recover it.
5. Keep the previous key decrypt-only until migration, backup retention, and rollback windows have all expired. Then disable it, observe a defined quarantine period, and finally destroy it under dual control and documented approval.
6. Trigger emergency rotation/revocation on suspected compromise, credential exposure, staff/role change affecting custody, or KMS policy breach. The scheduled rotation interval is an organization/security-owner decision and must be recorded in the deployment runbook; it has not been selected here.

## Access-audit requirements

- Emit a structured event for every KMS operation and policy change: timestamp, workload identity, key ID/version, operation, allow/deny outcome, request correlation ID, environment, and reason code. Do not log plaintext, raw DEKs/KEKs, bearer tokens, or PHI.
- Export KMS/HSM provider audit events and application PHI-access events to an independently administered, append-only/WORM destination with retention and alerting. Restrict deletion and retention-policy changes to a separate security custodian.
- Alert on decrypt spikes, denied key operations, unusual workload identities, policy/key changes, off-hours administrative actions, and attempts to use a production key from non-production.
- Reconcile provider logs with application audit records. Require periodic access reviews and break-glass reports with two-person approval.

## Release gates still open

| Gate | Current evidence | Production acceptance |
|---|---|---|
| KMS/HSM provider selected and tenant provisioned | Not provided | Provider, region, account/tenant, key IDs and ownership documented |
| Workload identity and least privilege | Not wired to application | Live allow/deny tests and policy export |
| Envelope encryption via KMS | Application keyring only | KMS-wrapped DEK, context binding and key version verified |
| Automated/controlled rotation | Application keyring rotation only | Old/new-key migration, restore test and revocation evidence |
| Immutable access audit | DB audit events only | Provider and app events retained in WORM/immutable sink |
| Independent assurance | Internal CI checks only | External KMS policy review and independent penetration test |

**Do not represent production PHI key management as complete until these gates have actual deployment evidence.**

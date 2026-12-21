# CellForge Security Operations — Authentication, PHI and KMS

## Authentication

- API authentication is required by default in every environment.
- Public self-registration is disabled by default.
- Only an authenticated administrator can create accounts or assign roles.
- The initial administrator is provisioned only by the one-time local CLI `scripts/create_admin.py`.
- The dashboard keeps an access token in page memory only; reloading clears the session.
- Access tokens default to 30 minutes; Production rejects lifetimes above 60 minutes.

## Provision the first administrator

Apply migrations, then run the one-time CLI from the project root:

```powershell
python scripts/create_admin.py --email admin@example.org --full-name "CellForge Administrator"
```

The script asks for the password without echoing it, acquires a database transaction lock, and refuses to create another bootstrap admin.

## PHI envelope encryption

The application uses AES-256-GCM to encrypt patient HLA/antigen profiles, CAR design details, simulation outcomes, protocol values, batch results, and PHI JSON objects. Every encryption uses a fresh 96-bit nonce and authenticated additional data. Versioned ciphertext envelopes distinguish local-key records from KMS-wrapped records.

### Local provider — development and isolated Staging

- `PHI_KEY_PROVIDER=local`
- `PHI_ENCRYPTION_KEYS`: JSON map of key IDs to base64-encoded 32-byte keys.
- `PHI_ENCRYPTION_ACTIVE_KEY_ID`: key ID used for new local-provider writes.
- Keep previous key IDs in the protected secrets store until all records and objects encrypted with them have been migrated.

The local provider is for development and isolated CI/Staging. It is not an approved Production key-custody control.

### AWS KMS provider — mandatory for Production

Production refuses startup unless all of the following are true:

- `PHI_KEY_PROVIDER=aws-kms`
- `PHI_KMS_KEY_ID` names a symmetric KMS key or alias with encrypt/decrypt usage.
- `PHI_KMS_REGION` identifies the key's AWS region.
- The runtime receives AWS credentials through an IAM role/workload identity. Static `S3_ACCESS_KEY` / `S3_SECRET_KEY` values are optional; when both are empty, boto3 uses the standard workload credential chain.
- If static S3 keys are used for a non-AWS S3-compatible endpoint, both must be supplied and must be strong, non-example values.
- IAM permissions are restricted to `kms:GenerateDataKey` and `kms:Decrypt` on the designated KMS key, and only the minimum required S3 actions on the designated bucket.
- PostgreSQL uses `sslmode=verify-full`; Redis and Celery use `rediss://`; the S3 endpoint uses HTTPS.

The application uses envelope encryption. KMS generates a 256-bit data key and returns both its plaintext and KMS-wrapped form. The application uses the plaintext data key for AES-256-GCM encryption and stores the wrapped data key with the ciphertext. Reads unwrap the data key with KMS, using the same encryption context. The context contains only fixed, non-secret application/purpose values; patient identifiers, emails, or PHI must never be included because encryption-context values can appear in CloudTrail logs.

One DEK per process and purpose is cached in memory to avoid an AWS KMS request for each encrypted database field. Each value still gets a fresh AES-GCM nonce. Python cannot promise physical zeroization of immutable byte strings; restrict process lifetimes and IAM permissions accordingly.

KMS tests use a fake client and make no real AWS calls. No KMS key was created and no paid AWS service was invoked during this code work. Actual IAM role, key policy, CloudTrail, TLS certificate, and account-level configuration must be verified in the target AWS account before Production deployment.

### Controlled local-key to KMS migration

1. Back up and verify both database and object storage.
2. Put the old local keyring in `PHI_LEGACY_LOCAL_KEYS` and set `PHI_LEGACY_LOCAL_ACTIVE_KEY_ID`, using the deployment secrets manager. Do not put it in the normal application configuration.
3. Set the active provider to `aws-kms`, with the KMS key ID and region configured.
4. Apply Alembic migration `003`; it validates and decrypts legacy local envelopes, then rewrites them as KMS envelopes.
5. Run `scripts/re_encrypt_storage.py` in dry-run mode; review the report, then run with `--apply` during a maintenance window. Legacy local objects are authenticated, decrypted, and rewrapped to KMS.
6. Verify no CFDB1/CFOBJ1 envelopes remain, perform authenticated read-back and restore testing.
7. Remove `PHI_LEGACY_LOCAL_KEYS` and its active-key ID from the runtime secret store only after the verified migration and backup-retention review.

For simple rotation within the same KMS key, AWS KMS manages backing key material rotation for existing wrapped data keys. Moving data to a different KMS key requires a controlled rewrap/re-encryption run and verification. HSM custody, external attestation, separation of duties, and independent audit evidence remain distinct controls.


## Opaque object-store names

New object names are HMAC-SHA256 digests derived using the independent `STORAGE_KEY_HMAC_SECRET`. Patient, design, protocol and simulation identifiers are not present in new object names. Keep the HMAC key stable and in a secrets manager, distinct from JWT, database, Redis, S3, and KMS credentials. Do not rotate it by changing the secret value alone.

Run `python scripts/rekey_storage_objects.py` for a read-only dry run. The report stores only SHA-256 fingerprints of old/new object names. After verified backup and a canary, run `python scripts/rekey_storage_objects.py --apply --limit 10`; it copies each object, verifies authenticated read-back, and updates the DB pointer in a transaction. Old names are retained unless `--delete-old` is explicitly supplied. Deletion happens only after the new object is readable and the database pointer commit succeeds.


## Privacy-safe audit identifiers

Audit `resource_id` values are HMAC-SHA256 pseudonyms derived with the dedicated `AUDIT_HMAC_SECRET` and the resource type. The secret must be stable, at least 32 random bytes, independently generated and distinct from storage HMAC, JWT, database, Redis and object-storage secrets. The admin audit API exposes the pseudonym, not the raw patient/design/simulation identifier.

Audit detail uses an allowlist of operational metadata only (model version, inference source, one-time provisioning method and object-key fingerprints). Unknown fields, patient/design IDs, email addresses, HLA/antigen data, and arbitrary nested payloads are omitted. Preserve the key in the secret manager so event references remain correlatable across deployments.


## Database backup and recovery

The Staging smoke workflow performs a restore drill on each tested commit:

1. It creates a PostgreSQL custom-format dump using the matching PostgreSQL 16 client.
2. The dump is encrypted with the active CellForge AES-256-GCM provider (local keyring in isolated CI; KMS envelope provider when configured).
3. The plaintext dump is removed before the restore step.
4. The encrypted artifact is decrypted to a mode-0600 temporary file and restored into a separate temporary database.
5. The workflow checks that the restored database contains the synthetic migration fixture, then removes the temporary database and files.

The CI restore drill proves the backup envelope and basic PostgreSQL restore path in an isolated environment. It does not prove Production backup scheduling, retention policy, cross-region replication, immutable/object-lock retention, recovery-point objective (RPO), recovery-time objective (RTO), or restoration of a Production backup under the Production IAM/KMS policy. Before Production use, schedule encrypted backups to a separate restricted account/region, configure retention and versioning/object lock, alert on failed jobs, and run periodic full restore drills under a controlled recovery role. Never keep plaintext dump artifacts outside short-lived mode-0600 restore workspaces.


## Full-history secret-scan triage

Gitleaks scans the full Git history with redacted output. The current baseline allowlist is intentionally narrow: exact test-only deterministic values, specific public research accession identifiers in `data/real/candidate_studies.json`, one published SHA-256 checksum, one non-secret metadata field name, and a legacy development-only sample key in the historical `.env.example`. Each exception is constrained by both file path and exact line pattern. The generic-api-key detector remains enabled for all other content.

The historical sample key in `.env.example` is publicly visible and must be treated as compromised; it is not used by the current configuration, and must never be reused for any deployment. No production credential was identified in the 46 redacted findings that were triaged. This is a point-in-time review, not proof that no secret has ever existed in any inaccessible branch, fork, artifact, or external deployment. If a future Gitleaks result does not match one of the narrow allowlists, it remains a blocking finding and must be investigated; rotate any credential that may have been active.


## Bandit finding visibility

The Security workflow now stores the complete Bandit JSON output, including Low-severity observations, while a separate gate fails on Medium/High findings. This prevents the report from hiding lower-severity observations while preserving the merge-blocking threshold. Low findings must still be reviewed and dispositioned; the gate threshold is not a declaration that Low findings are harmless.

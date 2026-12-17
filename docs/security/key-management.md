# Production PHI key management with AWS KMS

## Purpose

Production refuses to start with the plaintext environment key provider. It requires `PHI_ENCRYPTION_KEY_PROVIDER=aws_kms`. The application uses AES-256-GCM for PHI values and stores only KMS-wrapped data-encryption keys in `PHI_ENCRYPTION_KEYS_JSON`.

## Provision a wrapped data key

Use an identity allowed to call `kms:GenerateDataKey` on the intended symmetric KMS key:

```bash
python scripts/generate_kms_data_key.py \
  --kms-key-id arn:aws:kms:eu-central-1:123456789012:key/REPLACE_WITH_KEY_ID \
  --region eu-central-1 \
  --label phi-2026-01
```

The script calls `GenerateDataKeyWithoutPlaintext`, so plaintext key material is never returned to the provisioning script. It prints only the ciphertext-only keyring entry. Store the generated configuration in the protected deployment secret store, not in Git. The KMS ciphertext is bound to the application, purpose, and application-level key ID through an AWS KMS `EncryptionContext`; the runtime supplies the same context on decrypt, so a wrapped key cannot be silently reassigned to another application key label.

## Runtime configuration

Set these values in the production secret/configuration system:

```text
APP_ENV=production
PHI_ENCRYPTION_ENABLED=true
PHI_ENCRYPTION_KEY_PROVIDER=aws_kms
PHI_ENCRYPTION_KMS_KEY_ID=arn:aws:kms:eu-central-1:123456789012:key/REPLACE_WITH_KEY_ID
AWS_REGION=eu-central-1
PHI_ENCRYPTION_ACTIVE_KEY_ID=phi-2026-01
PHI_ENCRYPTION_KEYS_JSON={...ciphertext-only keyring JSON from the generator...}
```

The API and worker runtime identities need `kms:Decrypt` for the configured key. The provisioning identity needs `kms:GenerateDataKeyWithoutPlaintext`. Prefer workload IAM roles or short-lived identity federation; do not place AWS access keys in the repository or container image.

At startup, the application calls KMS to unwrap every configured data key. Startup fails closed if KMS is unavailable, the IAM policy is insufficient, a ciphertext blob is invalid, or the active key is missing.

## Rotation

1. Generate a new wrapped data key with a new application key ID.
2. Add the new ciphertext entry to the keyring while retaining every old key needed to decrypt existing records.
3. Change `PHI_ENCRYPTION_ACTIVE_KEY_ID` to the new key ID and deploy through the protected release pipeline.
4. Re-encrypt existing rows and object-storage records with the supported PHI migration tooling before removing an old data key.
5. Keep the same KMS key identifier for automatically rotated KMS key material, or retain the prior KMS key and access policy until all old wrapped data keys have been migrated.

## Operational evidence still required

This repository includes the AWS KMS provider and mocked unit tests. It does not prove that a real AWS account, KMS key, IAM role, CloudTrail trail, or HSM-backed key policy is configured. Before Production approval, run the staging/production smoke test using the real KMS key and runtime IAM role, verify the CloudTrail decrypt events, and retain the evidence. HSM-backed CloudHSM or custom key-store deployments require a separately validated AWS KMS key configuration.
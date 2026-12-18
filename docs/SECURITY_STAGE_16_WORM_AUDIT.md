# Production IAM and immutable audit export

## Scope and status

CellForge now contains a production-only S3 workload-identity path and a bounded audit exporter for AWS S3 Object Lock. The exporter writes privacy-minimized JSON Lines batches with HMAC-derived actor/resource references, SSE-KMS encryption, S3 Compliance-mode retention, and SHA-256 read-back verification.

This is an implementation and operating procedure. It does **not** mean an AWS account, role, KMS key, Object Lock bucket or scheduled export has already been provisioned or exercised. Production stays blocked until the owner completes and retains the live evidence described below.

## Production environment variables

Set these through the deployment platform's secret manager or workload configuration. Never commit the HMAC key or cloud credentials.

| Variable | Requirement |
|---|---|
| `S3_USE_IAM_ROLE` | `true` |
| `S3_ACCESS_KEY` / `S3_SECRET_KEY` | Empty. Static credentials are rejected. |
| `S3_ENDPOINT` | HTTPS endpoint for the production S3 service |
| `S3_REGION` | Region of the production object-storage bucket |
| `PHI_ENCRYPTION_PROVIDER` | `aws_kms` |
| `PHI_KMS_KEY_ID` / `PHI_KMS_REGION` | Full customer-managed KMS key ARN and matching region |
| `AUDIT_WORM_ENABLED` | `true` |
| `AUDIT_WORM_BUCKET` | Dedicated S3 bucket with Object Lock enabled and versioning enabled |
| `AUDIT_WORM_REGION` | AWS region containing the WORM bucket |
| `AUDIT_WORM_KMS_KEY_ID` | Full customer-managed KMS key ARN in `AUDIT_WORM_REGION` |
| `AUDIT_WORM_HMAC_KEY` | Independently generated high-entropy secret, 32+ characters |
| `AUDIT_WORM_RETENTION_DAYS` | 365–36500 days; select the actual period through legal/compliance review |

For ECS task roles, EKS IRSA or another supported workload identity, let the AWS SDK default credential chain retrieve short-lived credentials. Do not set `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` or `AWS_SESSION_TOKEN`.

## S3 bucket and KMS prerequisites

1. Create a dedicated bucket for audit exports. Enable S3 Object Lock at bucket creation, keep versioning `Enabled`, and prevent unrelated workloads from writing to the bucket.
2. Select a retention policy with the data owner and counsel. The exporter uses per-object `COMPLIANCE` retention. Compliance-mode objects cannot be deleted or have retention shortened before expiry, including by the account root user.
3. Create a customer-managed symmetric KMS key for audit-object encryption. Keep it separate from the PHI data key where separation of duties requires it.
4. Configure key policy and IAM so the specific CellForge workload role can use only the required key and bucket operations. The exact KMS and S3 resources must be substituted by the platform owner; do not broaden them to `*`.

### Example least-privilege IAM policy

Replace the bucket name, region and key ARN with owner-controlled resource identifiers. Attach this to the application workload role, not a human administrator identity.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InspectAuditObjectLockBucket",
      "Effect": "Allow",
      "Action": [
        "s3:GetBucketVersioning",
        "s3:GetBucketObjectLockConfiguration"
      ],
      "Resource": "arn:aws:s3:::cellforge-audit-worm"
    },
    {
      "Sid": "WriteAndVerifyImmutableAuditObjects",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:GetObjectRetention",
        "s3:PutObjectRetention"
      ],
      "Resource": "arn:aws:s3:::cellforge-audit-worm/cellforge-audit/v1/*"
    },
    {
      "Sid": "UseOnlyTheAuditExportKmsKey",
      "Effect": "Allow",
      "Action": [
        "kms:DescribeKey",
        "kms:GenerateDataKey",
        "kms:Decrypt"
      ],
      "Resource": "arn:aws:kms:eu-central-1:123456789012:key/00000000-0000-0000-0000-000000000000"
    }
  ]
}
```

The KMS key policy must also authorize the role. The bucket policy should deny non-TLS requests and restrict writers to the designated workload role and audit prefix. The security owner should review the final IAM policy and bucket policy before attaching them.

## Export operation

The exporter is deliberately bounded. The default is read-only dry-run.

1. Choose a durable checkpoint `after_id` maintained by the deployment scheduler or operations system.
2. Preview the next batch:

   ```bash
   python scripts/export_audit_to_worm.py --after-id 0 --limit 500
   ```

3. Review only the metadata output: event count, ID range, object key, SHA-256 and retention date. Do not copy raw audit records into tickets or CI logs.
4. Apply the same range:

   ```bash
   python scripts/export_audit_to_worm.py --after-id 0 --limit 500 --apply
   ```

5. Advance the external checkpoint to the returned `next_after_id` **only** after `uploaded_and_verified` or `already_present`. On errors, keep the old checkpoint and investigate.
6. Repeat with the next range. Use a single-flight scheduler or lease so two independent workers do not advance the checkpoint concurrently.

The exporter checks bucket versioning and Object Lock, writes an S3 Compliance-retained object encrypted with the configured KMS key, then reads the object version back and verifies the KMS key, retention mode/date and SHA-256. A repeated identical range is idempotent while its existing object meets the configured retention.

The JSONL export contains audit row ID, UTC timestamp, action/resource type, allowlisted detail metadata, and HMAC-SHA-256 references for actor/resource IDs. It never writes raw actor IDs, patient references, resource IDs, email addresses, passwords, bearer tokens or arbitrary detail fields.

## Required live evidence before production approval

Retain, outside the application database and source repository:

- AWS account and region identifiers, bucket ARN, Object Lock enabled state, bucket versioning state and default/bucket retention policy.
- KMS key ARN, key state, automatic-rotation state and reviewed key policy.
- Workload-role identity evidence and the exact attached least-privilege IAM policy.
- A live export result containing object key, version ID, batch ID range, SHA-256, SSE-KMS key identity, Compliance retention date and read-back verification result.
- Evidence that an ordinary application role cannot delete the audit object or shorten retention.
- The scheduler definition, secure checkpoint storage, alerting on export lag/failure and an operator recovery procedure.

CI uses fake clients for deterministic unit tests. It does not create AWS resources, invoke a real KMS key, prove a cloud IAM policy, or prove that a production scheduler is running. An independent reviewer should verify the live configuration and evidence before accepting this release gate.

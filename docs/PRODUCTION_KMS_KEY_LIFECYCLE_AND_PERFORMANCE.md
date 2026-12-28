# Production Key Management and Performance Readiness — 2026-12-18

## Status boundary

This document records a target architecture and a sizing/test proposal. It is **not evidence that production KMS/HSM or a real production environment has been provisioned**. At the current release checkpoint:

- Application-level AES-256-GCM encryption and key-ID-aware keyring behavior are implemented and covered by tests.
- The application currently receives `PHI_ENCRYPTION_KEYS_JSON` through environment configuration. It does not call an external KMS/HSM API and does not prove hardware-backed key custody.
- CI staging is ephemeral and uses PostgreSQL, Redis, MinIO, API and a Celery worker. It is not the eventual production infrastructure.
- No production vCPU/RAM/DB sizing or representative production load profile was supplied in the repository. The profile below is a provisional planning proposal, not a measured or customer-approved environment.
- User-facing/clinical deployment and real PHI storage remain blocked until the external key-custody, infrastructure, audit and independent assurance gates are closed.

## 1. Proposed production KMS/HSM architecture

**Proposed initial provider:** AWS KMS with a customer-managed symmetric encryption key (CMK). This is a design recommendation only; account, region, key ARN, IAM role and KMS integration have not been provisioned or verified.

Use envelope encryption:

1. A production KMS CMK acts as the key-encryption key (KEK). It is never exported to the application, source repository, CI variables or backups.
2. The application obtains a fresh 256-bit data-encryption key (DEK) from KMS using `GenerateDataKey`. The plaintext DEK is used only in process memory to encrypt a data item with AES-256-GCM; the encrypted DEK (wrapped DEK) is stored with the ciphertext, nonce/tag, KMS key ARN/version and non-sensitive encryption-context metadata.
3. Decryption calls KMS `Decrypt` to unwrap the DEK, then verifies/decrypts the AES-GCM payload. Bind the KMS encryption context and AES-GCM AAD to the application, environment, tenant token, object/column namespace and data class. Do not put patient names, MRNs, emails, free text or other direct identifiers in KMS context.
4. Production must fail closed if KMS is unavailable, the key is disabled/revoked, the key ID is unknown, the context mismatches, or AES-GCM authentication fails. There must be no fallback to plaintext or environment-stored root keys.
5. The workload identity receives only the cryptographic operations and key ARN(s) it needs. Key creation, key policy changes, deletion scheduling and break-glass recovery belong to separate security-admin identities with MFA and dual approval. Use private service endpoints where supported, TLS certificate validation and egress restrictions.

Before implementation, record the selected AWS account, region, key ARN, service role, KMS key policy, provider assurance evidence and whether the selected service/key path meets the organization's HSM requirements. The term “KMS” alone must not be interpreted as proof of hardware-backed custody.

## 2. Rotation, rewrap, revocation and recovery

Separate the two layers of rotation:

- **CMK material rotation:** enable the provider-supported automatic rotation for the symmetric customer-managed key (AWS KMS default interval is annual unless a custom period is configured). AWS KMS rotation changes the key material used by the same logical KMS key, and KMS can transparently decrypt ciphertext created with retained earlier key material. However, CMK rotation does **not** rotate application DEKs or re-encrypt application data. See the [AWS KMS key rotation guide](https://docs.aws.amazon.com/kms/latest/developerguide/rotate-keys.html).
- **DEK rotation / incident rotation:** periodically or upon compromise generate new DEKs for new writes, and run a controlled rewrap/re-encryption migration for historical records/objects. Read with the historical wrapped DEK, decrypt and authenticate the payload, re-encrypt with a new DEK, write atomically, verify hashes/counts, then retain old wrapped keys/CMK access until backup and restore checks prove the migration complete.
- **New CMK migration:** for provider/account/region change or key compromise, create a new CMK, dual-read only during the approved migration window, rewrap every DEK, verify restoration from backups, and only then schedule retirement of the old key. Deletion must have a recovery/retention window and two-person approval.
- **Revocation and outage:** disable or revoke access in a test environment, confirm the application fails closed, emits an alert, and does not silently fall back. Re-enable/recover only through the documented break-glass workflow and verify decryptability against backups.
- Preserve historical key versions until every live record, exported object, backup and archived evidence has been restored or rewrapped and independently verified.

Required drills: KMS outage, denied decrypt, disabled CMK, rotation, rewrap migration, backup restore, key-loss recovery and key-compromise response. Record timestamps, key IDs (never key material), object/row counts, pre/post hashes, errors and approver identities.

## 3. Access audit and tamper resistance

Use two complementary audit streams:

1. **Provider-level key-use audit:** retain AWS CloudTrail management events, including KMS cryptographic operations such as `GenerateDataKey` and `Decrypt`, plus `CreateKey`, `PutKeyPolicy`, rotation, disable, schedule deletion and denied requests. AWS documents CloudTrail capture of KMS API calls and cryptographic operations in its [KMS CloudTrail logging guide](https://docs.aws.amazon.com/kms/latest/developerguide/logging-using-cloudtrail.html). Do not configure the trail to exclude KMS events. Deliver logs to a separately administered encrypted S3 bucket/account with log-file validation, Object Lock/WORM retention, restricted read roles and alerting for unusual decrypt volume, denied calls, policy changes and administrative activity.
2. **Application-level PHI audit:** log actor/service identity, operation, resource class, tenant token, KMS key ID, correlation ID, decision/result and timestamp. Never log plaintext DEKs, PHI payloads, access tokens or direct patient identifiers. Forward the event stream to a separately administered immutable sink. The current application audit records are database-backed and are not immutable/WORM; the current implementation does not yet satisfy this production requirement.

Access review cadence: quarterly and on every role/policy change; break-glass access is time-bound, ticketed, dual-approved and reviewed after use. Retain provider and application audit records according to the final privacy/regulatory schedule, which is not yet set for a production deployment.

## 4. Provisional performance target and workload

### Actual target environment currently evidenced

| Component | Actual production specification in repository | Verification |
|---|---|---|
| API compute | Not supplied | Not verified |
| Worker compute | Not supplied | Not verified |
| Database engine/version, vCPU/RAM/storage/HA | Not supplied | Not verified |
| Redis service tier/HA/TLS | Not supplied | Not verified |
| Object storage provider/region/tier | Not supplied | Not verified |
| Network, region, TLS termination and connection pooler | Not supplied | Not verified |

### Proposed starting profile for a production-like load test (not a claim about the deployed target)

| Component | Initial test profile |
|---|---|
| API | 2 replicas, each 4 vCPU / 16 GiB RAM |
| Celery worker | 2 worker instances, each 4 vCPU / 16 GiB RAM; begin with bounded concurrency of 2 per worker |
| Production database | Managed PostgreSQL 16+, 8 vCPU / 32 GiB RAM, HA enabled, encrypted SSD storage and point-in-time recovery |
| Redis/Celery | Managed authenticated HA Redis, initial 2 vCPU / 8 GiB RAM; TLS and private networking |
| Object storage | Managed S3-compatible service with server-side encryption, versioning and lifecycle/backup policy; do not use CI MinIO as a production-equivalence claim |

This is a deliberately conservative starting profile for load-test planning. It must be reconciled with the actual hosting account, region, database service and budget before it becomes the production target.

### Representative acceptance workload to run in that environment

- 50 authenticated concurrent research users.
- 10 requests/second sustained for 30 minutes, with a 30 requests/second five-minute burst.
- Within that load, model-backed `/therapy/plan` requests capped at 2 requests/second initially; API reads, authentication, audit, object-storage reads/writes and queued batch jobs represented in a recorded mix.
- At least 100 complete model-backed plans, at least 100 batch jobs with bounded patient counts, plus separate storage upload/download and worker restart/queue-recovery scenarios.
- Use a pinned dataset and synthetic identifiers only. Record test generator/version, random seed, request mix, concurrency, run duration, warm-up, cache state, DB pool size, worker concurrency, CPU/RAM, DB IOPS/connection saturation, queue lag, error rate and percentile latencies.

### Current CI baseline and margin

The current CI TRL supporting-software artifact (run 50246286561, `trl5-evidence`) reports a synthetic harness with 30 model-backed plans, 100% success, p50 25.1 ms, p95 45.9 ms, 100% concurrent-success result and 3 audit events/plan. It does **not** state the runner's vCPU/RAM, production database class, achieved RPS, workload mix or sustained concurrency profile. It is therefore a functional micro-benchmark, not a production throughput measurement.

For a provisional p95 objective of 500 ms per model-backed plan, the observed isolated-CI p95 is 10.9x below that budget (500 ms / 45.9 ms). This is latency-budget headroom only; it is **not** a 10.9x throughput guarantee. No defensible production RPS prediction can be inferred from 30 synthetic CI plans. The acceptance target for the proposed production-like test is p95 <= 500 ms, p99 <= 1 s, HTTP/worker error rate < 1%, and no sustained queue growth after the burst; these are proposed gates to test, not current measured results.

Required before release: execute the above workload on the selected production-equivalent resources and database, publish raw load-test output and a hardware/configuration record, and compare p50/p95/p99, throughput, saturation, queue lag and error rates. Do not extrapolate production capacity from the current CI run.

## 5. Release-gate status

| Gate | Current status |
|---|---|
| AES-256-GCM application encryption | Implemented and internally tested |
| Versioned keyring and old-key-read/new-key-write behavior | Application-level tests pass |
| External KMS/HSM adapter and actual key custody | **NOT IMPLEMENTED / NOT VERIFIED** |
| Provider CloudTrail/WORM access-audit integration | **NOT IMPLEMENTED / NOT VERIFIED** |
| Production target vCPU/RAM/database confirmed | **NOT PROVIDED** |
| Production-equivalent workload/throughput benchmark | **NOT RUN** |
| Production backup/restore and key rotation drill | **NOT VERIFIED** |
| Independent third-party penetration test | **NOT PERFORMED** |

The production gates must stay open until actual provider configuration, integration-test output, provider audit events, load-test results and independent review are attached to the exact release SHA.

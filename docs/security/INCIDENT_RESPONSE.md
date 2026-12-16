# CellForge security incident response runbook

**Revision:** 1.0 — 2026-12-17  
**Applies to:** development and controlled research demonstrators using public/de-identified data only.

## 1. Severity
- **SEV-1:** suspected disclosure of credentials, patient identifiers/PHI, cross-project data, signing keys, or confirmed unauthorized privileged access.
- **SEV-2:** confirmed integrity compromise, unauthorized object/API access, audit tampering, or exploitable high-severity vulnerability without evidence of data disclosure.
- **SEV-3:** service outage, worker backlog, failed backups, or non-sensitive data corruption.
- **SEV-4:** suspicious event or low-impact policy deviation with no confirmed compromise.

Any suspected PHI exposure is handled as SEV-1 even though PHI use is prohibited.

## 2. Immediate containment
1. Record UTC time, reporter, affected service, environment, incident ID and observed indicators.
2. For SEV-1/2, stop ingestion and affected workers; restrict the API or isolate the affected environment.
3. Revoke active sessions/tokens and rotate affected application, database, Redis, object-store, GitHub and bootstrap credentials.
4. Disable public object access and restrict affected buckets/projects.
5. Preserve logs, audit records, CI artifacts, object metadata and relevant disk snapshots; do not overwrite or delete evidence.
6. Do not copy sensitive payloads into issue trackers, chat, logs or public reports.

## 3. Investigation
- Identify assets, accounts, projects, objects, data classifications and time window affected.
- Review API access logs, project-scoped audit events, authentication events, worker logs, S3 access logs and CI history.
- Determine whether confidentiality, integrity or availability was affected.
- Record evidence hashes and maintain a chain-of-custody log.
- Assess external notification and contractual/regulatory obligations with the responsible organization; this runbook does not make legal determinations.

## 4. Recovery
1. Patch or disable the affected capability.
2. Restore from a known-good, verified backup where necessary.
3. Verify database migrations, object checksums, RBAC boundaries, API readiness and worker/queue health.
4. Reissue credentials only after root cause containment.
5. Re-run the relevant unit, integration, DAST and recovery tests.

## 5. Closure and learning
- Produce a signed incident report containing timeline, root cause, scope, data impact, evidence hashes, actions, owner and follow-up dates.
- Conduct a post-incident review and update the threat model and tests.
- Retain the report under the organization's approved retention schedule.

## 6. Current operational status
This is a documented runbook, not evidence that an exercise has occurred. CellForge has not yet completed an independent incident-response tabletop, backup restoration exercise, immutable audit deployment or a production security review. No live PHI or production operations are authorized.

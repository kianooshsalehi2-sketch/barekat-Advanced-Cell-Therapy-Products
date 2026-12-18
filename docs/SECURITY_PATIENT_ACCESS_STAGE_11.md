# CellForge patient-scoped access and transaction controls

## Patient access model
Authenticated users require an explicit active row in `patient_access` for each patient. Grants are `read` or `manage`; a read grant cannot create designs, simulations, protocols, therapy plans or batch jobs. The patient creator receives a `manage` grant in the same transaction as patient creation. There is no implicit administrator bypass.

Administrators grant access with `POST /api/v1/patients/{patient_id}/access` and revoke it with `DELETE /api/v1/patients/{patient_id}/access/{user_id}`. An administrator cannot grant access to their own account. Access denial is recorded with redacted audit metadata and returns a not-found response to avoid confirming a patient's existence.

Existing patients are intentionally not auto-assigned to users during migration because the historical schema does not record a reliable owner. They remain inaccessible to authenticated users until an administrator explicitly grants access. Do not infer patient ownership from account creation dates, roles, or identifiers.

## Batch jobs
Each batch job persists its initiating user and exact patient-ID scope. The worker verifies job ownership and the submitted patient list, then rechecks active account status and manage grants before processing. The results endpoint rechecks read access for every patient in the batch.

## Atomic therapy plan
CAR design, simulation, protocol and audit rows are written in one SQL transaction. External object writes are tracked and compensating deletes are attempted if a later stage or the SQL commit fails. A cleanup error is logged by namespace and exception type only; it does not overwrite the original exception. Since object storage and SQL do not share a distributed transaction, this is a compensation strategy rather than a formal cross-system two-phase commit.

## Verified boundaries
- Design-to-patient and protocol-to-patient consistency checks remain enforced by the domain service.
- Model evaluation CSV paths remain confined to `data/raw` and bounded by size and row count.
- Staging/production startup requires a loadable model artifact; the staging smoke script trains into the mounted model directory before starting the API.
- Database clinical fields and patient-associated object JSON use application-layer encryption when PHI encryption is enabled; staging and production configuration rejects disabled encryption.
- Login rejects inactive accounts and public registration authorization is checked before email lookup.


## Opaque patient-reference enforcement (Stage 15)

New API patient references must have the exact form `CFP_<32 lowercase hexadecimal characters>`. The researcher console generates the 128-bit token with the browser Web Crypto `getRandomValues` CSPRNG; the API validates the format on patient creation, design, simulation, protocol, therapy-plan and batch requests, and on patient-specific routes.

The reference is pseudonymous, not anonymous. CellForge must not contain a reference-to-identity lookup table. Any necessary re-identification mapping must remain in a separately controlled system with distinct access controls. Never encode a name, medical-record number, telephone number, birth date, national identifier or any other direct identifier in a patient reference.

Patient audit events store domain-separated HMAC-SHA-256 pseudonyms in `AuditLog.resource_id`, keyed by the high-entropy application secret; this prevents simple dictionary matching of low-entropy historical identifiers. The audit secret is never included in the audit row or event. Rotating the application secret intentionally changes the pseudonym for future events and therefore breaks direct correlation with prior audit resource tokens. Allowlisted audit details continue to exclude patient fields. Database foreign keys and object-storage paths still use the opaque reference as a linkage key, not as direct identity data.

**Compatibility requirement:** existing patient records whose identifiers do not match the new format are rejected by the new patient routes. Before upgrading a deployment containing legacy records, perform a separately reviewed, recoverable pseudonymization migration across patient, access-grant, design, simulation, protocol, batch-job and object-storage references. Do not delete the old-to-new mapping until record counts, referential integrity, object access and backup restoration have been verified.

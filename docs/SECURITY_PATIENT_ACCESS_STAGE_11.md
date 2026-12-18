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

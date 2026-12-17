# CellForge research-user pilot protocol

**Purpose:** demonstrate usability and engineering completeness of the frozen CellForge research workflow in a relevant research environment. This is not a clinical utility study and does not authorize diagnosis, treatment decisions or processing of live PHI.

## Minimum participants and sessions

- At least three real participants representing bioinformatics, research scientist and operator/research-engineering roles.
- Two independent sessions per participant on the same frozen build (minimum six sessions).
- Use public/de-identified cohort metadata and synthetic profiles only. Never enter patient identifiers or confidential health information.
- Obtain organizational approval and participant consent under the host institution's applicable process before running the sessions.

## Frozen build record

Record the Git commit SHA, Docker image digest, environment configuration version (never secrets), database migration level, dashboard/browser version, and hashes of the public cohort manifest and evidence bundle.

## Tasks to observe

1. Sign in with a role-appropriate account and open a project.
2. Inspect cohort provenance, assay, endpoint, timepoint and explicit inclusion/exclusion notes.
3. Run or retrieve a permitted research-only analysis; do not promote a model.
4. Inspect the aggregate validation report and identify the non-promotable status.
5. Export the evidence bundle and verify its manifest/hash.
6. Find and explain one audit event.
7. Identify a blocked action (clinical-use, model promotion, PHI or GMP) and explain why it is blocked.

## Session record template

Use the repository CSV template at `data/trl/TRL5_RESEARCH_USER_SESSION_TEMPLATE.csv`. It is a blank, 42-row scaffold (six sessions × seven protocol tasks) with placeholder pseudonymous codes and role categories only. Placeholder rows are not participant records. Replace placeholders only after institutional approval and consent; enter no names, emails, patient identifiers, clinical records or PHI. Keep the approved anonymized session evidence in the institution-approved location and link only its evidence ID/hash in the readiness register.

## Session record

For each session record:
- pseudonymous participant code (do not enter name or email);
- role category and session number (1 or 2);
- task completion (complete / partial / blocked);
- time per task, observed errors and severity;
- unsafe actions correctly blocked;
- qualitative feedback and improvement request;
- facilitator and date, under the institution's approved process.

Do not collect clinical records, patient data or other PHI in the session record.

## Acceptance

- Six sessions are complete, representing three real users and two sessions each.
- No unresolved critical workflow blocker.
- All task failures and usability issues are assigned severity and owner.
- Aggregate evidence is reviewed by the product owner and at least one independent research stakeholder.
- Store anonymized session evidence in the institution-approved location, hash the export, and link its evidence ID in the TRL-5 readiness register.

**Current status (2026-12-17): NOT STARTED.** The protocol exists; no real user sessions or feedback are claimed.

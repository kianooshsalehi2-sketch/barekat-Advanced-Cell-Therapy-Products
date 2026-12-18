# API Reference

Base: `/api/v1` — Interactive docs: `/docs` (only when `DEBUG=true`) — Dashboard: `/dashboard/` — Metrics: `/metrics`

**Global restriction:** CellForge v2 is research-only. CAR design creation, model-dependent simulation, protocol-draft, batch and end-to-end plan routes require scientist access. Model-derived design, simulation, batch-result and model-metric registry reads also require scientist access; clinician accounts cannot consume those outputs through the API. Responses expose clinical_use_allowed=false and treatment_decision_support_allowed=false. No generated output is a treatment recommendation.

## Health

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Readiness (DB) |
| GET | `/health` | Aggregate health |

## Auth

| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/register` | Register user; authenticated admins may provision viewer/clinician/scientist accounts |
| POST | `/auth/login` | Obtain JWT |
| GET | `/auth/challenge` | Short-lived one-time arithmetic challenge for login and anonymous/bootstrap registration |
| GET | `/auth/me` | Current profile |
| GET | `/auth/users` | Minimal account directory (admin only); excludes credential hashes |

Unauthenticated login and unauthenticated/bootstrap registration require the X-Human-Challenge-ID and X-Human-Challenge-Answer headers issued by GET /auth/challenge. Challenges expire after 120 seconds, allow up to three attempts, and are consumed on success. Staging/production store challenges in shared Redis; the process-local fallback is development-only. Challenge issuance is rate-limited to 20 requests/minute per client IP; login and registration remain separately rate-limited. Authenticated admin account provisioning does not need the public challenge because it already requires an active admin Bearer token and is audited.

The arithmetic task is a low-friction anti-automation layer, not a high-assurance CAPTCHA: sophisticated bots can solve arithmetic. Keep the existing shared rate limits and use a managed provider such as Turnstile/hCaptcha if threat modelling requires stronger proof of human interaction.

Roles: `viewer` < `clinician` < `scientist` < `admin`  
`AUTH_REQUIRED=false` allows access without a token only in development. Staging and production reject startup unless `AUTH_REQUIRED=true`, `DEBUG=false`, `SECRET_KEY` is a non-default secret of at least 32 characters, and `BOOTSTRAP_ADMIN_TOKEN` is configured with at least 32 characters. The first staging/production administrator must present the `X-Bootstrap-Token` header during registration; subsequent self-registration is forced to the `viewer` role unless an authenticated admin creates the account. Inactive users cannot log in, and invalid supplied bearer tokens are rejected.

## Patients / Designs / Therapy

| Method | Path | Description |
|--------|------|-------------|
| POST | `/patients/` | Register profile (clinician+) |
| GET | `/patients/{id}` | Read profile (viewer+) |
| POST | `/designs/` | Research-only CAR design (scientist+) |
| GET | `/designs/{id}` | Research-only design details (scientist+) |
| POST | `/simulations/` | Research-only simulation (scientist+) |
| GET | `/simulations/{id}` | Research-only result (scientist+) |
| POST | `/protocols/` | Research-only protocol draft (scientist+) |
| POST | `/therapy/plan` | Research-only design + simulation + draft protocol (scientist+) |
| POST | `/simulations/batch` | Research-only batch simulation (scientist+) |
| GET | `/jobs/{id}` | Research-only job/results (scientist+) |

## Patient-level access control

Patient access grants are separate from account roles. An active grant is required even for an administrator; the administrator account does not bypass patient isolation. The read permission permits profile reads to any active role. The manage permission is limited to scientist and admin accounts because model-dependent research routes also require the scientist role. Admins can use POST /patients/{id}/access to grant access and DELETE /patients/{id}/access/{user_id} to revoke it. GET /auth/users supplies the admin-only active/inactive account directory for these workflows and returns no credential hashes.

## ML

| Method | Path | Description |
|--------|------|-------------|
| GET | `/ml/governance` | Public model-use restrictions; no patient data |
| GET | `/ml/registry` | Model versions and metrics (scientist+) |
| POST | `/ml/evaluate` | CV evaluation on a CSV stored under `data/raw` only (scientist+); paths outside that directory are rejected |

## Audit

| Method | Path | Description |
|--------|------|-------------|
| GET | `/audit/` | Latest events, limit 1–200 (scientist+) |

## Model-use restrictions

- v2 is hard-locked to research_only; production promotion for v2 is rejected by code.
- Production startup fails closed unless a non-v2 model has real-research provenance, compatible independent external validation, validation of relevant clinical endpoints and adverse events, clinical safety review, human-factors validation, regulatory review, and a recorded governance approval reference.
- The simulation response retains legacy numeric fields for research reproducibility but suppresses clinical_narrative and adds research_only, clinical_use_allowed, treatment_decision_support_allowed, validation_status and use_notice. Historical records and stored batch results are sanitized before being returned.
- GET /ml/governance is public so the restriction remains visible even before authentication; it does not expose patient-specific information.

## Request validation and error contract

- Request bodies reject unknown fields, non-finite numeric values, unsupported CAR/HLA/antigen values, invalid identifiers, duplicate patient features, and out-of-range values. Invalid request data returns HTTP 422 without reflecting submitted values in the error body.
- Audit pagination is limited to 1–200 records. Batch requests accept 1–200 unique, valid patient identifiers.
- A CAR design cannot be reused with a different patient's profile; simulation/protocol requests return HTTP 409 for a mismatched patient-design relationship.
- Unknown resources return HTTP 404. Unexpected server errors return a generic HTTP 500 response; technical details are written to server logs and are not exposed to the caller.
- Model connection is exercised by the integration workflow and staging smoke test: model artifact loading, response inference, research-only governance fields, readiness, and end-to-end therapy-plan serialization are asserted. Staging must report the v2 model as `research_only`; this does not establish biological or clinical validation.


## Session logout and token revocation

- `POST /auth/logout` requires the caller's current Bearer access token and returns HTTP 204.
- On success, the account's `token_version` is incremented and a `user.logout` audit event is written.
- JWTs include a `ver` claim. Each authenticated request resolves the database user and checks that the token version equals the current account version. Tokens from before logout are rejected with HTTP 401.
- Revocation is account-wide: logging out invalidates all access tokens issued earlier for that account, not only the current browser tab. The browser console also clears its in-memory token.
- Apply Alembic migration `004_auth_token_version` before deploying this change. Tokens issued before the migration are treated as version 0 for compatibility.


## Patient pseudonymous identifier

Every new patient request must use a pseudonymous reference with the exact form `CFP_<32 lowercase hexadecimal characters>`. Generate 16 random bytes with a cryptographically secure random number generator (CSPRNG); do not use names, phone numbers, medical-record numbers, dates of birth or other identifying values. The researcher dashboard uses the browser Web Crypto API. API clients must generate the same format using a CSPRNG.

The reference is pseudonymous, not anonymous. Keep any re-identification mapping outside CellForge under separate access controls. Audit resource identifiers for patient resources are stored as domain-separated HMAC-SHA-256 pseudonyms keyed by the high-entropy application secret.

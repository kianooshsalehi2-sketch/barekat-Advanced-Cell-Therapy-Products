# API Reference

Base: `/api/v1` — Docs: `/docs` — Dashboard: `/dashboard/` — Metrics: `/metrics`

## Health

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Readiness (DB) |
| GET | `/health` | Aggregate health |

## Auth

| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/register` | Register user |
| POST | `/auth/login` | Obtain JWT |
| GET | `/auth/me` | Current profile |
| GET | `/auth/users` | Minimal user directory (authenticated admin only; password hashes excluded) |\n| POST | `/auth/users` | Administrator creates an account and assigns its initial role (12+ character password) |\n| PATCH | `/auth/users/{user_id}/role` | Administrator changes a role; the last active admin cannot be demoted |\n| PATCH | `/auth/users/{user_id}/status` | Administrator deactivates/reactivates an account; self-deactivation and removal of the last active admin are blocked |

Roles: `viewer` < `clinician` < `scientist` < `admin`  
`AUTH_REQUIRED=false` allows access without a token during development for ordinary application routes. The administrator user-directory and account-management endpoints always require an authenticated admin. Inactive users cannot log in; API requests using their previously issued tokens are rejected after deactivation.

## Research workspaces\n\n| Method | Path | Description |\n|--------|------|-------------|\n| POST | `/workspaces` | Create an owner-scoped research metadata workspace (clinician+) |\n| GET | `/workspaces` | List workspaces visible to the signed-in user; admins can list all |\n| GET | `/workspaces/{workspace_id}` | Read an owned workspace or any workspace as admin |\n| PATCH | `/workspaces/{workspace_id}` | Update name/description (owner or admin, clinician+) |\n| DELETE | `/workspaces/{workspace_id}` | Soft-archive a workspace (owner or admin, clinician+) |\n\nWorkspaces contain project metadata only. They do not provide tenant isolation for existing patient, design, simulation, or object-storage records.\n\n## Patients / Designs / Therapy

| Method | Path | Description |
|--------|------|-------------|
| POST | `/patients/` | Register profile |
| GET | `/patients/{id}` | Details |
| POST | `/designs/` | CAR design |
| GET | `/designs/{id}` | Design details |
| POST | `/simulations/` | Simulation |
| GET | `/simulations/{id}` | Result |
| POST | `/protocols/` | Illustrative non-GMP workflow template |
| POST | `/therapy/plan` | end-to-end |
| POST | `/simulations/batch` | batch async |
| GET | `/jobs/{id}` | Job status |

## ML

| Method | Path | Description |
|--------|------|-------------|
| GET | `/ml/registry` | Model versions |
| POST | `/ml/evaluate` | CV evaluation on a dataset (scientist+) |

## Audit

| Method | Path | Description |
|--------|------|-------------|
| GET | `/audit/` | Latest events (scientist+) |


## Dashboard role matrix

The static dashboard is served from the same origin as the API. It fixes API requests to the same-origin `/api/v1` path so bearer credentials are not sent to a user-supplied host.

| Dashboard function | Minimum role |
|---|---|
| Cohort registry, aggregate validation, model registry | Authenticated viewer |
| Synthetic profile creation, CAR design, simulation, batch jobs | Clinician |
| Audit event viewer | Scientist |
| User directory, account creation, role changes, account activation/deactivation | Administrator |\n| Workspace list/detail | Authenticated viewer (own workspaces; admin sees all) |\n| Workspace create/update/archive | Clinician |

JWTs are held only in page memory and cleared on sign-out or reload. The dashboard does not persist credentials in local or session storage. This interface is research-only and must not be used with live PHI.

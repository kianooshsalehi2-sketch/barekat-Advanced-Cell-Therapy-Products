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
| GET | `/auth/users` | Minimal user directory (authenticated admin only; password hashes excluded) |
| POST | `/auth/users` | Administrator creates an account and assigns its initial role (12+ character password) |
| PATCH | `/auth/users/{user_id}/role` | Administrator changes a role; the last active admin cannot be demoted |
| PATCH | `/auth/users/{user_id}/status` | Administrator deactivates/reactivates an account; self-deactivation and removal of the last active admin are blocked |

Roles: `viewer` < `clinician` < `scientist` < `admin`  
`AUTH_REQUIRED=false` allows access without a token during development for ordinary application routes. The administrator user-directory and account-management endpoints always require an authenticated admin. Inactive users cannot log in; API requests using their previously issued tokens are rejected after deactivation.

## Research workspaces and projects

| Method | Path | Description |
|--------|------|-------------|
| POST | `/workspaces` | Create an owner-scoped research workspace (clinician+) |
| GET | `/workspaces` | List workspaces visible to the signed-in user; admins can list all |
| GET | `/workspaces/{workspace_id}` | Read an owned workspace or any workspace as admin |
| PATCH | `/workspaces/{workspace_id}` | Update name/description (owner or admin, clinician+) |
| DELETE | `/workspaces/{workspace_id}` | Soft-archive a workspace (owner or admin, clinician+) |

A workspace is owned by its creator; platform admins can administer all workspaces. Each workspace contains first-class projects. Project ownership is inherited from the parent workspace.

## Patients / Designs / Therapy

| Method | Path | Description |
|--------|------|-------------|
| POST | `/patients/` | Register profile |
| GET | `/patients/{id}?project_id={id}` | Details in an owned project |
| POST | `/designs/` | CAR design |
| GET | `/designs/{id}?project_id={id}` | Design details in an owned project |
| POST | `/simulations/` | Simulation |
| GET | `/simulations/{id}?project_id={id}` | Result in an owned project |
| POST | `/protocols/` | Illustrative non-GMP workflow template |
| POST | `/therapy/plan` | end-to-end |
| POST | `/simulations/batch` | batch async |
| GET | `/jobs/{id}?project_id={id}` | Job status in an owned project |



## Projects and project-scoped research records

| Method | Path | Description |
|--------|------|-------------|
| POST | `/projects` | Create a project inside an owned active workspace (clinician+) |
| GET | `/projects?workspace_id={id}` | List projects in an owned workspace; optionally include archived projects |
| GET | `/projects/{project_id}` | Read an owned project or any project as admin |
| PATCH | `/projects/{project_id}` | Update project metadata (owner/admin, clinician+) |
| DELETE | `/projects/{project_id}` | Soft-archive a project; records remain available for owner read-only review |

Authenticated patient/design/simulation/protocol/therapy-plan/batch operations require a `project_id`. For create operations it is supplied in the JSON body. For record reads (`GET /patients/{id}`, `GET /designs/{id}`, `GET /simulations/{id}`, and `GET /jobs/{id}`) it is supplied as a query parameter. The API verifies that the project belongs to the caller's workspace before accessing data. Administrators can perform cross-workspace support and review.

Patient, CAR design, simulation, production protocol and batch-job rows carry a project foreign key. Object-storage keys are namespaced under `projects/{project_id}/`. The service layer validates patient/design/project consistency and the batch worker receives the project identifier explicitly. Archived projects and workspaces are read-only.

Existing records created before project scoping retain a NULL `project_id`; they are not silently assigned to a tenant. Authenticated project-scoped APIs cannot retrieve or modify these legacy unscoped rows. An explicit data-owner review and migration is required before legacy records can be assigned to projects.

## ML

| Method | Path | Description |
|--------|------|-------------|
| GET | `/ml/registry` | Model versions |
| POST | `/ml/evaluate` | CV evaluation on a dataset (scientist+) |

## Audit

| Method | Path | Description |
|--------|------|-------------|
| GET | `/audit/?project_id={id}` | Project events (owner scientist+); admins may omit project_id to review global administration and all project events |


## Dashboard role matrix

The static dashboard is served from the same origin as the API. It fixes API requests to the same-origin `/api/v1` path so bearer credentials are not sent to a user-supplied host.

| Dashboard function | Minimum role |
|---|---|
| Cohort registry, aggregate validation, model registry | Authenticated viewer |
| Synthetic profile creation, CAR design, simulation, batch jobs | Clinician |
| Audit event viewer | Scientist |
| User directory, account creation, role changes, account activation/deactivation | Administrator |
| Workspace list/detail | Authenticated viewer (own workspaces; admin sees all) |
| Workspace create/update/archive | Clinician |
| Project list/detail/select | Authenticated viewer (project owner; admin sees all) |
| Project create/update/archive | Clinician |

The dashboard exposes project creation and explicit project selection; data-entry and simulation actions remain disabled until an active project is selected. JWTs are held only in page memory and cleared on sign-out or reload. The dashboard does not persist credentials in local or session storage. This interface is research-only and must not be used with live PHI.

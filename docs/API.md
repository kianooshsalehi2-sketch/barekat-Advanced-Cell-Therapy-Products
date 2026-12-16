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

Roles: `viewer` < `clinician` < `scientist` < `admin`  
`AUTH_REQUIRED=false` allows access without a token during development for ordinary application routes. The administrator user-directory endpoint always requires an authenticated admin.

## Patients / Designs / Therapy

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
| User directory | Administrator |

JWTs are held only in page memory and cleared on sign-out or reload. The dashboard does not persist credentials in local or session storage. This interface is research-only and must not be used with live PHI.

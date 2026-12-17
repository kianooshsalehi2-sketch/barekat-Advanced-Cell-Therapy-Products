# API Reference

Base: `/api/v1` — Docs: `/docs` — Dashboard: `/dashboard/` — Metrics: `/metrics`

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
| POST | `/auth/register` | Register user |
| POST | `/auth/login` | Obtain JWT |
| GET | `/auth/me` | Current profile |

Roles: `viewer` < `clinician` < `scientist` < `admin`  
`AUTH_REQUIRED=false` allows access without a token during development.

## Patients / Designs / Therapy

| Method | Path | Description |
|--------|------|-------------|
| POST | `/patients/` | Register profile |
| GET | `/patients/{id}` | Details |
| POST | `/designs/` | Research-only CAR design (scientist+) |
| GET | `/designs/{id}` | Research-only design details (scientist+) |
| POST | `/simulations/` | Research-only simulation (scientist+) |
| GET | `/simulations/{id}` | Research-only result (scientist+) |
| POST | `/protocols/` | Research-only protocol draft (scientist+) |
| POST | `/therapy/plan` | Research-only design + simulation + draft protocol (scientist+) |
| POST | `/simulations/batch` | Research-only batch simulation (scientist+) |
| GET | `/jobs/{id}` | Research-only job/results (scientist+) |

## ML

| Method | Path | Description |
|--------|------|-------------|
| GET | `/ml/governance` | Public model-use restrictions; no patient data |
| GET | `/ml/registry` | Model versions and metrics (scientist+) |
| POST | `/ml/evaluate` | CV evaluation on a dataset |

## Audit

| Method | Path | Description |
|--------|------|-------------|
| GET | `/audit/` | Latest events (scientist+) |

## Model-use restrictions

- v2 is hard-locked to research_only; production promotion for v2 is rejected by code.
- Production startup fails closed unless a non-v2 model has real-research provenance, compatible independent external validation, validation of relevant clinical endpoints and adverse events, clinical safety review, human-factors validation, regulatory review, and a recorded governance approval reference.
- The simulation response retains legacy numeric fields for research reproducibility but suppresses clinical_narrative and adds research_only, clinical_use_allowed, treatment_decision_support_allowed, validation_status and use_notice. Historical records and stored batch results are sanitized before being returned.
- GET /ml/governance is public so the restriction remains visible even before authentication; it does not expose patient-specific information.

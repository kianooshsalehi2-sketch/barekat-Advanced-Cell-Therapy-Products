# API Reference

Base: /api/v1 — Dashboard: /dashboard/ — Metrics: /metrics

**Research-only scope:** The dashboard and research API currently have no account system or authentication. There are no login, registration, profile, logout, JWT or role-based access routes. The dashboard is intended for isolated research/test environments only; do not expose it to public networks or use it with identifiable patient data. Model v2 is not clinically validated and outputs are not treatment guidance.

## Health

| Method | Path | Description |
|---|---|---|
| GET | /health/live | Liveness |
| GET | /health/ready | Readiness |
| GET | /health | Aggregate health |

## Research workflow

| Method | Path | Description |
|---|---|---|
| POST | /patients/ | Register research profile with pseudonymous identifier |
| GET | /patients/{id} | Read research profile |
| POST | /designs/ | Create research CAR design |
| GET | /designs/{id} | Read design details |
| POST | /simulations/ | Run research simulation |
| GET | /simulations/{id} | Read research result |
| POST | /protocols/ | Create research protocol draft |
| POST | /therapy/plan | End-to-end design, simulation and draft protocol |
| POST | /simulations/batch | Batch simulation |
| GET | /jobs/{id} | Read batch job and results |

## ML

| Method | Path | Description |
|---|---|---|
| GET | /ml/governance | Public model-use restrictions |
| GET | /ml/registry | Model versions and governance status |
| POST | /ml/evaluate | Evaluate CSV datasets stored under data/raw only |

## Audit and metrics

| Method | Path | Description |
|---|---|---|
| GET | /audit/ | Research/operations audit events (limit 1–200) |
| GET | /metrics | Prometheus metrics when enabled |

## Use restrictions

- v2 is locked to research_only; clinical use and treatment decision support are prohibited.
- Responses suppress clinical narratives and state clinical_use_allowed=false and treatment_decision_support_allowed=false.
- Input validation rejects unsupported values, invalid identifiers, duplicate features, non-finite numbers and out-of-range values.
- Audit records remain actorless because there is no identity subsystem.
- Since this iteration has no authentication, it is not suitable for multi-user, production or patient-data deployments. Run only in a controlled and isolated environment.

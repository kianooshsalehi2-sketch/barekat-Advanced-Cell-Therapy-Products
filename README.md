# barekat-Advanced-Cell-Therapy-Products

Platform for designing and simulating personalized cell therapies (CAR-T) — version **0.3**. Software-level automated TRL-5 evidence passed in CI's simulated multi-service staging environment (synthetic M/R/S validation plus Docker, PostgreSQL, Redis, S3-compatible storage, API and worker integration). Clinical/biological model validity is not established. See [TRL assessment](docs/TRL.md).

## Features

- Recording HLA profiles and tumor antigen expression
- Target selection and CAR construct design
- Response simulation with a **trained model**, CRS, neurotoxicity and Explainability
- Clinical narrative understandable to physicians
- Model evaluation (CV, Se/Sp with CI) and version registry
- Auth (JWT) + RBAC + Audit trail
- Prometheus metrics and operator dashboard

## Quick Start

```bash
cp .env.example .env
make setup
make infra
make migrate
make generate-data
make train
make evaluate
make api
```

- API Docs: http://localhost:8000/docs
- Dashboard: http://localhost:8000/dashboard/
- Metrics: http://localhost:8000/metrics
- S3-compatible object store (SILO/MinIO API): http://localhost:9001

## Example

```bash
curl -X POST http://localhost:8000/api/v1/patients/ \
  -H "Content-Type: application/json" \
  -d '{
    "patient_id": "CT_0001",
    "hla_profile": [{"allele": "HLA-A*02:01", "copies": 1}],
    "antigen_expression": [{"antigen": "CD19", "expression_pct": 78.5}]
  }'

curl -X POST http://localhost:8000/api/v1/therapy/plan \
  -H "Content-Type: application/json" \
  -d '{"patient_id": "CT_0001", "dose_cells": 1e8}'
```

## Documentation

- [Architecture & roadmap](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Infrastructure](docs/INFRASTRUCTURE.md)

## Roadmap

| Phase | Status |
|-----|--------|
| 1 Scaffold | ✅ |
| 2 Trust (model, explain, auth, audit, metrics) | ✅ |
| 2.5 Software TRL-5 evidence (CI simulated staging and M/R/S checks passed) | ✅ |
| 3 Clinical UX | ⏳ |
| 4 Strict Compliance | ⏳ |

## TRL 5 Validation

```bash
make validate-trl5   # report: docs/validation/TRL5_REPORT.md
```

Note: the product response model's M1-M6 tests use synthetic cohorts. A separate PBMC research baseline has been evaluated on a small external cohort, but it does not validate the current HLA/antigen model. No clinical validation has been performed. See [real-cohort research report](docs/REAL_DATA_VALIDATION.md) and [TRL assessment](docs/TRL.md).

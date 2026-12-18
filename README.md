# CellForge — Research Platform

Research-only software for exploring CAR-T design concepts and reproducible in-silico workflows — software version **0.3**, authenticated research console **v0.5**. Software integration tests have passed in a simulated CI staging environment. The v2 response model has **not** been validated on a compatible independent biological cohort or clinically validated; it is not a production model or a treatment-decision tool. No output may be used for diagnosis, treatment selection, CAR-T dose selection, or clinical management of CRS, ICANS or ICAHT. See [Model-use governance](docs/MODEL_USE_GOVERNANCE.md) and [TRL assessment](docs/TRL.md).

## Features

- Recording HLA profiles and tumor antigen expression
- Target selection and CAR construct design
- Exploratory response simulation with an explicitly research-only model status
- Synthetic CRS/neurotoxicity scenario outputs for software testing only
- Model explainability and version/provenance metadata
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
# Generate a fresh 128-bit pseudonymous reference; never use PHI or a medical-record number.
PATIENT_ID="$(python -c 'import secrets; print("CFP_" + secrets.token_hex(16))')"

curl -X POST http://localhost:8000/api/v1/patients/ \
  -H "Content-Type: application/json" \
  -d "{
    \"patient_id\": \"$PATIENT_ID\",
    \"hla_profile\": [
      {\"allele\": \"HLA-A*02:01\", \"copies\": 1},
      {\"allele\": \"HLA-DRB1*01:01\", \"copies\": 1}
    ],
    \"antigen_expression\": [
      {\"antigen\": \"CD19\", \"expression_pct\": 78.5},
      {\"antigen\": \"CD20\", \"expression_pct\": 15.0},
      {\"antigen\": \"BCMA\", \"expression_pct\": 4.0},
      {\"antigen\": \"HER2\", \"expression_pct\": 12.0},
      {\"antigen\": \"EGFR\", \"expression_pct\": 18.0},
      {\"antigen\": \"PD-L1\", \"expression_pct\": 8.0},
      {\"antigen\": \"MUC1\", \"expression_pct\": 21.0},
      {\"antigen\": \"CEA\", \"expression_pct\": 6.0}
    ]
  }"

curl -X POST http://localhost:8000/api/v1/therapy/plan \
  -H "Content-Type: application/json" \
  -d "{\"patient_id\": \"$PATIENT_ID\", \"target_antigen\": \"CD19\", \"car_version\": \"CARv2\", \"dose_cells\": 1e8}"
```

## Documentation

- [Architecture & roadmap](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Infrastructure](docs/INFRASTRUCTURE.md)
- [Stage 11 real-data integration, provenance, and compatibility gates](docs/DATA_INTEGRATION_STAGE_11.md)
- [Research-only real-cohort validation report](docs/REAL_DATA_VALIDATION.md)
- [Comprehensive current TRL-5 gate assessment](docs/TRL5_CURRENT_ASSESSMENT.md)
- [Staging deployment and recovery runbook](docs/STAGING_OPERATIONS_RUNBOOK.md)
- [Research-user acceptance protocol](docs/RESEARCH_USER_ACCEPTANCE_PROTOCOL.md) — protocol prepared; user sessions not yet executed.
- [Independent penetration-test scope](docs/INDEPENDENT_PENETRATION_TEST_SCOPE.md) — external test not yet performed.
- [Backup/restore smoke check](scripts/backup_restore_smoke_test.sh) — isolated staging only; creates and removes a temporary database and synthetic S3 object.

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

Model-use restriction: v2 is locked to research_only; its outputs are not available to the clinician role. The API exposes a public /api/v1/ml/governance endpoint and marks every simulation response with clinical_use_allowed=false and treatment_decision_support_allowed=false. Production startup is blocked until a future, non-v2 model passes the independent biological, clinical endpoint, safety, human-factors and regulatory release gates. A separate PBMC baseline does not validate v2. See [Model-use governance](docs/MODEL_USE_GOVERNANCE.md), [real-cohort research report](docs/REAL_DATA_VALIDATION.md) and [TRL assessment](docs/TRL.md).


## Model testing suite

`tests/test_model_testing.py` covers inference input validation (finite values, antigen-expression bounds, supported CAR versions and HLA dosage), zero-filled incomplete feature maps, prediction output/governance flags, Expected Calibration Error behavior, CAR-type subgroup metric coverage, and deterministic training/predictions on seeded simulator cohorts. Simulator-derived checks are engineering regression tests only; they do not establish biological independence, clinical calibration, or clinical validity.


See the [six-area engineering readiness matrix](docs/RELEASE_READINESS_MATRIX.md), [staging operations runbook](docs/STAGING_OPERATIONS_RUNBOOK.md), [research-user acceptance protocol](docs/RESEARCH_USER_ACCEPTANCE_PROTOCOL.md), [research-user session record](docs/RESEARCH_USER_SESSION_RECORD.md), [independent penetration-test scope](docs/INDEPENDENT_PENETRATION_TEST_SCOPE.md), [penetration-test provider checklist](docs/PENETRATION_TEST_PROVIDER_CHECKLIST.md), and [backup/restore smoke test](scripts/backup_restore_smoke_test.sh).

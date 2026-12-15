# CellForge — CAR-T Research and Simulation Platform

Version **0.3.0**. CellForge is a research-stage software platform for CAR-T design workflows, response analysis and therapy simulation.

**Current product-level maturity assessment: TRL 3.** A previous repository report describes TRL 5 for a narrow software-only simulation scope using synthetic cohorts. That report does not establish biological or clinical validity, real-cohort validation, or TRL 5 for the complete product. See the [current TRL assessment](docs/TRL.md) and [TRL 5 acceptance matrix](docs/trl/TRL5_ACCEPTANCE_MATRIX.md).

This software is not a medical device and is not approved to guide treatment decisions.

## Features

- Patient HLA profile and tumor-antigen expression records
- Target selection and CAR construct design
- Response simulation and research-model evaluation
- CRS and neurotoxicity simulation outputs (currently heuristic, not validated clinical models)
- Explainability and clinical-style narrative generation
- JWT authentication, RBAC and audit trail
- Prometheus metrics and operator dashboard
- Docker-based development stack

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

The commands `make generate-data` and `make train` run the legacy synthetic demo path. Synthetic data is a development/test fixture only; it is not evidence of biological validity.

## Real-cohort research baseline

A separate research-only response baseline is available for the staged GSE267097 feature export:

```bash
make train-real-response
make fetch-gse325315
make fetch-gse200296
make qc-gse200296
```

This uses 52 patients after reproducing the six source-notebook exclusions and performs leave-one-patient-out internal evaluation. It is not independently externally validated, is not wired into the production API, and must not be used for clinical prediction.

The GSE325315 public cfRNA count matrix and GEO sample metadata can be acquired and checked with `make fetch-gse325315`. This creates local source files, a sample metadata CSV and a SHA-256 intake report; it does not train a cfRNA model.

The GSE200296 CD22 CAR-T NanoString CRS cohort can be acquired and checked with `make fetch-gse200296`. The intake validates all 43 RCC samples against GEO metadata and creates an unnormalized probe-by-sample count matrix with SHA-256 provenance. Its reported 40:3 CRS/no-CRS balance is too imbalanced for a stand-alone clinical predictor; the cohort is exploratory only. A separate `make qc-gse200296` command generates descriptive raw-count and instrument-attribute summaries without interpreting clinical labels or training a model.

See:
- [Real-data pipeline and cohort restrictions](docs/real-data/CELLFORGE_REAL_DATA_PIPELINE.md)
- [Real cohort registry](data/real/candidate_studies.json)
- [Immutable file manifest](data/real/manifest.json)

## API and operations

- API Docs: http://localhost:8000/docs
- Dashboard: http://localhost:8000/dashboard/
- Metrics: http://localhost:8000/metrics
- MinIO: http://localhost:9001

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Infrastructure](docs/INFRASTRUCTURE.md)
- [TRL assessment](docs/TRL.md)
- [TRL 5 acceptance matrix](docs/trl/TRL5_ACCEPTANCE_MATRIX.md)

## Validation

```bash
make test
make lint
make validate-trl5
python scripts/validate_real_data.py
python scripts/train_real_response_baseline.py
```

The existing TRL-5 report evaluates a synthetic simulation environment. The real-data baseline is a separate exploratory analysis and does not by itself raise the product to TRL 5. A product-level TRL 5 decision requires the relevant environment, full-stack end-to-end testing and independent real-cohort evidence described in the acceptance matrix.

### Research cohort registry API

- `GET /api/v1/ml/research/cohorts` — list source-backed CAR-T cohorts and their data-readiness gates.
- `GET /api/v1/ml/research/cohorts/{accession}` — inspect one cohort's public metadata and permitted-use restrictions.

These are read-only, research-only endpoints. They do not expose patient-level rows or make clinical predictions.

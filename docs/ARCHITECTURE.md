# Architecture — barekat Advanced Cell Therapy Products

## Overview

Platform for designing and simulating personalized cell therapy (CAR-T):

```
Patient Omics → Target Selection → CAR Design → ML Simulation → Protocol → Clinician Narrative
```

## Components

| Layer | Tech | Role |
|-------|------|------|
| API | FastAPI | REST for patient, design, simulation, ML, Auth |
| Worker | Celery + Redis | Batch simulation, train, generate |
| DB | PostgreSQL | patients, designs, simulations, users, audit |
| Object store | MinIO | Profiles, designs, results |
| ML | scikit-learn standardized logistic regression (v2) | Response prediction + local occlusion explanation |

## Domain Model

- **Patient**: HLA + tumor antigen expression
- **CarDesign**: Receptor structure (scFv, costim, CD3ζ)
- **Simulation**: Response probability, CRS, neurotoxicity, explainability
- **ProductionProtocol**: Cell manufacturing instructions
- **User / AuditLog**: Identity and operation tracing

## Inference

1. Inference loads `MODEL_PATH/RESPONSE_MODEL` (default: `/data/models/response_predictor_v2.pkl` in Docker Compose).
2. Development can fall back to the explicit `heuristic` mode when no model artifact exists; staging/production must be configured with a trained model artifact and must not silently use the fallback.

## Evolution Roadmap

| Phase | Status | Content |
|-----|--------|--------|
| 1 — Scaffold | ✅ | Docker, API, pipeline, synthetic data |
| 2 — Trust | ✅ | Model in serve, explainability, eval, auth, audit, metrics, dashboard |
| 2.5 — TRL 5 | ✅ | Validation harness, public dashboard/API smoke matrix, actorless audit, pre-specified acceptance criteria |
| 3 — Clinical UX | ⏳ | Richer UI, protocol PDF, HITL |
| 4 — Compliance | ⏳ | PHI encryption, GDPR delete, stricter Part 11 |
| 5 — Platform | ⏳ | MLflow, K8s, drift monitoring |

## Current Status (Appendix)

| Capability | Status |
|--------|--------|
| Patient registration / CAR design / simulation / protocol | ✅ |
| Trained model in inference | ✅ |
| Explainability + clinical narrative | ✅ |
| Evaluation + model registry | ✅ |
| Dashboard-only API + Audit | ✅ |
| Prometheus `/metrics` | ✅ |
| Operator dashboard | ✅ (minimal) |
| Full React frontend | ❌ |
| MLflow / K8s | ❌ |

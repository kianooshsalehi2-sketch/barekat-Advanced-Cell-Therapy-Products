# CellForge Architecture and Implementation Status

**Assessment date:** 2026-12-15  
**Product scope:** Research-stage CAR-T design, response-analysis and simulation platform  
**Whole-product maturity:** TRL 3; selected software/infrastructure components have partial TRL 4 evidence.

CellForge is a research and engineering platform. It is not a medical device, does not provide validated clinical predictions, and does not authorize patient-treatment or manufacturing decisions.

## 1. System overview

```text
Public research sources
        |
        v
Allow-listed ingestion and provenance
        |
        v
Modality-specific manifests, QC and reconciliation
        |
        v
Research analysis / candidate evaluation
        |
        v
Aggregate research API and dashboard

Application workflow:
User -> Static dashboard -> FastAPI -> domain services
                              |          |
                              v          v
                         PostgreSQL   Celery worker
                                          |
                                      Redis broker
                                          |
                                      MinIO storage
```

The public-cohort research pipeline is separate from the legacy synthetic demonstration path. Downloaded cohorts are not automatically pooled: cfRNA, tumor-tissue expression, PBMC metadata, plasma miRNA and NanoString toxicity data have different biological modalities and endpoint semantics.

## 2. Implemented technology

| Layer | Current implementation | Responsibility |
|---|---|---|
| User interface | Static HTML, CSS and JavaScript dashboard | Research/application views; this is not a React frontend |
| API | FastAPI / Python | REST endpoints, validation and application services |
| Domain and persistence | SQLAlchemy, PostgreSQL, Alembic | Application entities, persistence and schema migrations |
| Background work | Celery with Redis | Asynchronous tasks and worker execution |
| Object storage | MinIO-compatible storage | Research artifacts and application files |
| Machine learning | scikit-learn | Research baselines, synthetic simulation and candidate-model evaluation |
| Packaging | Docker and Docker Compose | Reproducible development/integration environment |
| CI | GitHub Actions | Lint, unit tests, research-data checks, simulation checks, image build and Compose smoke tests |

The Python package and some historical configuration paths still use the legacy `barekat_cell_therapy` namespace. The user-facing product identity is CellForge; the package rename is not yet complete.

## 3. Research-data path

1. A dataset is registered with its source accession, modality, intended research role and known limitations.
2. An allow-listed ingestion script acquires approved public files and records provenance, byte counts and SHA-256 hashes.
3. Dataset-specific validators check sample identifiers, matrix dimensions, labels and metadata reconciliation.
4. Analysis scripts produce cohort-level research reports and candidate artifacts.
5. Read-only research endpoints expose aggregate validation results; patient-level rows are not returned by the aggregate validation response.

A dataset is considered research-only until its sample identity, endpoint, timepoint, modality and cohort independence have been reviewed. A successful download or a passing data-integrity check does not make a dataset suitable for model training or independent validation.

## 4. Model and inference governance

- The legacy synthetic response-model path is a development/demo path. Synthetic metrics are not evidence of biological predictive validity.
- GSE267097 and GSE325315 results are research baselines. They are not approved production models.
- GSE325315 Cohort 3 is a same-institution held-out cohort, not multi-site external validation. Its current exploratory baseline has weak discrimination and is not promotable.
- Tumor-tissue cohorts such as GSE248835 and the Moffitt assay subseries are orthogonal signature-research candidates; they are not direct plasma-cfRNA validation cohorts.
- CRS, ICANS and ICAHT are separate endpoints. Current available cohorts do not support validated predictors for these outcomes. CRS and neurotoxicity outputs in the legacy simulation path remain heuristic.
- Model training registers candidates; it does not automatically promote them. Production inference must fail closed when no approved, hash-matched release exists.

No model is currently approved for production or clinical use.

## 5. Security and operational boundaries

The application includes JWT authentication, role-based access control and audit-related components. Production readiness still requires a deployment-specific security review, secure secrets and encryption configuration, access-control verification, data-retention policy, operational monitoring and a documented threat model.

The Docker Compose and CI integration checks demonstrate an automated test environment. They do not establish a production deployment, real-world operational validation, or handling of protected health information in a live environment.

The manufacturing workflow is illustrative and non-GMP. It is not a validated manufacturing protocol, controlled batch record or release authorization.

## 6. Current capability assessment

| Capability | Evidence-based status |
|---|---|
| FastAPI, database and worker integration | Implemented; automated integration checks exist |
| Docker image and Compose smoke test | CI-tested; not a production deployment |
| Static operator/research dashboard | Implemented; not a full React application |
| Public research-data ingestion | Multiple datasets staged with provenance/QC; several remain metadata-only or quarantined |
| Real-cohort response analysis | Exploratory baselines only; independent multi-site validation remains open |
| CRS / ICANS / ICAHT prediction | Not validated; endpoint-specific data and controls are insufficient |
| Model release governance | Candidate-only controls implemented; no qualifying production model |
| Clinical and GMP qualification | Not established |

## 7. Development roadmap

| Workstream | Current status | Exit evidence |
|---|---|---|
| Research-data integrity | In progress | Reconciled sample/subject manifests, endpoint definitions, provenance and independent review |
| Response-model validation | In progress | Locked independent multi-site cohort, prespecified thresholds, calibration and subgroup analysis |
| Toxicity research | Blocked | Separate adequate cohorts and validated endpoint/timepoint mappings for CRS, ICANS and ICAHT |
| Application integration | Partial | Target workflow demonstrated end-to-end in a relevant research environment |
| Security and operations | Partial | Production configuration review, threat model, retention/deletion controls and operational evidence |
| Product-level TRL 5 | Not met | All critical acceptance gates in `docs/trl/TRL5_ACCEPTANCE_MATRIX.md` satisfied with dated, reproducible evidence |

## 7.1 Current gated maturity milestone

The active milestone is **TRL 4**, not TRL 5. The project must first complete controlled-environment integration evidence for the research-stage software prototype: API/database migrations, Redis-backed Celery task execution, MinIO object round-trips, aggregate research API privacy checks, production-configuration guard tests, and a green CI run on one exact commit. The [TRL 4 acceptance matrix](trl/TRL4_ACCEPTANCE_MATRIX.md) is the controlling gate. TRL 5 work must not be treated as started until that gate is accepted.

## 8. Source-of-truth documents

- [Product overview and setup](../README.md)
- [Current TRL assessment](TRL.md)
- [TRL 5 acceptance matrix](trl/TRL5_ACCEPTANCE_MATRIX.md)
- [Real-data pipeline](real-data/CELLFORGE_REAL_DATA_PIPELINE.md)

A green CI run is necessary engineering evidence, but it is not by itself a product-level TRL upgrade.

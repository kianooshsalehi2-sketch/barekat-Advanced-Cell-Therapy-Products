# CellForge Architecture and Implementation Status

**Assessment date:** 2026-12-17  
**Product scope:** Research-stage CAR-T design, response-analysis and simulation platform  
**Whole-product maturity:** **TRL 4** for the complete declared research, engineering and in-silico simulation product, supported by exact-head 9-job Push/PR CI on `9cb86ac468869cfe18ab7f2f73c2e698eacd69fd`. Biological predictors remain exploratory/non-promotable; no clinical or production use is qualified.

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
User -> Static dashboard -> FastAPI -> project access guard -> domain services
                              |                    |                 |
                              v                    v                 v
                         PostgreSQL         Project/Workspace   Celery worker
                              |               authorization          |
                              |                                     Redis
                              |                                       |
                              +-------------------------------> MinIO storage
                                                   project-prefixed object keys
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

## 5. Workspace, project and resource boundaries

Workspaces are owner-scoped containers. Projects belong to one workspace and inherit its owner; platform administrators have cross-workspace administrative access. A workspace/project is not a PHI-compliance boundary and does not replace encryption at rest or infrastructure isolation.

Authenticated patient, CAR design, simulation, protocol, therapy-plan and batch operations are project-scoped. Create requests carry `project_id` in the JSON body; resource reads require it as a query parameter. The service layer checks patient/design/project consistency, and batch workers receive and verify the project identifier before processing. Archived workspaces and projects are read-only.

The `patients`, `car_designs`, `simulations`, `production_protocols` and `batch_jobs` tables carry a project foreign key. Project-related object keys are stored under `projects/{project_id}/`; subject identifiers are hashed in profile/protocol object-key components. Project-scoped audit events are visible only to a scientist who owns the project or to a platform administrator; only administrators can request the global audit view.

Migrations 004–006 add the Project entity, project references and scoped audit metadata. Existing pre-Stage-5 records are preserved with `project_id=NULL`; they are not auto-assigned and cannot be read or modified through authenticated project-scoped API routes until they are explicitly reviewed and migrated. There is no silent tenant assignment.

The dashboard lets a signed-in user create and select an active project. Patient creation, design, simulation and batch actions remain disabled until a project is selected. The selection and bearer token exist only in page memory and are cleared when the session ends or the page reloads.

## 6. Security and operational boundaries

The application includes JWT authentication, role-based access control and audit-related components. Production readiness still requires a deployment-specific security review, secure secrets and encryption configuration, access-control verification, data-retention policy, operational monitoring and a documented threat model.

The Docker Compose and CI integration checks demonstrate an automated test environment. They do not establish a production deployment, real-world operational validation, or handling of protected health information in a live environment.

The manufacturing workflow is illustrative and non-GMP. It is not a validated manufacturing protocol, controlled batch record or release authorization.

## 7. Current capability assessment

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

## 8. Development roadmap

| Workstream | Current status | Exit evidence |
|---|---|---|
| Research-data integrity | In progress | Reconciled sample/subject manifests, endpoint definitions, provenance and independent review |
| Response-model validation | In progress | Locked independent multi-site cohort, prespecified thresholds, calibration and subgroup analysis |
| Toxicity research | Blocked | Separate adequate cohorts and validated endpoint/timepoint mappings for CRS, ICANS and ICAHT |
| Application integration | TRL 4 controlled-environment integration accepted | Complete research-stage software workflow integrated and tested; broader relevant-environment demonstration remains a TRL 5 gate |
| Security and operations | Partial | Production configuration review, threat model, retention/deletion controls and operational evidence |
| Product-level TRL 5 | Not met | All critical acceptance gates in `docs/trl/TRL5_ACCEPTANCE_MATRIX.md` satisfied with dated, reproducible evidence |

## 8.1 Current gated maturity milestone

Stage 5 engineering controls—dashboard, account lifecycle, workspace/project lifecycle, project-scoped authorization, audit visibility and migration safety—are implemented and covered by the current passing exact-head unit, browser and integration jobs. The complete declared research-stage product is accepted at **whole-product TRL 4** in a controlled environment. Scientific model qualification, PHI encryption/key management, production deployment and relevant-environment validation remain separate TRL 5+ gates. See the [TRL 4 acceptance matrix](trl/TRL4_ACCEPTANCE_MATRIX.md) and [dated whole-product acceptance record](reports/WHOLE_PRODUCT_TRL4_ACCEPTANCE_2026-12-17.md).

## 9. Source-of-truth documents

- [Product overview and setup](../README.md)
- [Current TRL assessment](TRL.md)
- [TRL 5 acceptance matrix](trl/TRL5_ACCEPTANCE_MATRIX.md)
- [Real-data pipeline](real-data/CELLFORGE_REAL_DATA_PIPELINE.md)

A green CI run is necessary engineering evidence, but it is not by itself a product-level TRL upgrade.

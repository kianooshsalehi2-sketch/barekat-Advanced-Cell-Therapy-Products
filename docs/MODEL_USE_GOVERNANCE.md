# CellForge model-use governance

**Effective state:** model v2 is locked to RESEARCH ONLY.  
**Production model:** none (production_version: null).  
**Biological and clinical validation:** not established.

## Permitted scope

CellForge v2 may be used only for software engineering, research prototyping, exploratory analysis and reproducibility testing under an appropriate research protocol. Synthetic M1-M6 scores, simulator cohorts, Docker/Compose smoke tests and a separate PBMC baseline do not establish validity for the v2 HLA/tumor-antigen feature schema.

The separate PBMC research baseline uses immune-cell abundance and pathway features; it is not a surrogate external validation dataset for v2. No independent, feature-compatible patient cohort has yet validated v2.

## Prohibited use

Do not use v2 outputs for diagnosis or patient risk classification; treatment selection or prioritization; individual CAR construct selection; CAR-T cell dose selection or protocol authorization; prediction or clinical management of CRS, ICANS or ICAHT; or replacing/overriding qualified clinical judgment.

The numerical response score, predicted class, toxicity simulation, longitudinal curves and generated protocol draft are not validated clinical outputs. They must not be interpreted as patient-specific recommendations.

## Technical enforcement

1. data/models/registry.json has production_version null; v2 is research_only.
2. The registry always records v2 as research_only, including non-promotion registration with real-research provenance, and refuses to promote v2 even if supplied with asserted approval flags.
3. Future production promotion of a non-v2 model requires real-research provenance, compatible independent external validation, clinical endpoint validation, CRS/ICANS/ICAHT validation, clinical safety review, human-factors validation, regulatory review and a non-empty governance approval reference.
4. Production application startup fails closed unless the loaded model has passed that release gate.
5. In the current dashboard-only iteration, research API routes are not gated by user accounts or roles. Operate only in an isolated research environment; do not expose endpoints to public traffic or use identifiable patient data.
6. Every simulation API response, including historical database rows and stored batch results, includes research_only=true, clinical_use_allowed=false, treatment_decision_support_allowed=false, validation_status=not_established and an explicit notice. Legacy clinical_narrative text is never re-exposed.
7. GET /api/v1/ml/governance exposes the non-patient-specific restrictions publicly, and the dashboard displays a persistent warning.

The CI staging environment is permitted to load v2 only to test software integration. A healthy staging service is not evidence that the model is clinically valid or cleared for production use.

## Release evidence still required

Before any future clinical-use claim, the project needs a feature-compatible independent patient cohort with source-level identity reconciliation; prespecified external validation with adequate sample sizes and uncertainty intervals; independent patient-level evidence for CRS, ICANS and ICAHT; analytical/clinical safety review; representative user/human-factors validation; regulatory assessment; and documented governance approval. Passing engineering CI alone cannot satisfy these requirements.

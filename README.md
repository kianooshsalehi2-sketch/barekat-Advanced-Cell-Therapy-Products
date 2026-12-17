# CellForge — CAR-T Research and Simulation Platform

Version **0.3.0**. CellForge is a research-stage software platform for CAR-T design workflows, response analysis and therapy simulation.

**Whole-product technology maturity: TRL 4** for the complete declared research, engineering and in-silico simulation product, accepted on source revision `9cb86ac468869cfe18ab7f2f73c2e698eacd69fd` and validated by the complete 9-job [Push CI run #747](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49916278125) and [Pull Request CI run #748](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49916292551). The evidence covers the integrated research product: CAR design and simulation workflows, public/de-identified cohort intake and provenance/QC, candidate-only research analysis, toxicity research boundaries, aggregate reporting, user/project controls, dashboard, API, database, worker and object storage in a controlled environment. Biological predictors remain exploratory/non-promotable; this is not clinical validation and does not authorize diagnosis, treatment selection, patient-care decisions, GMP manufacturing, live PHI processing or production deployment. See the [whole-product TRL assessment](docs/TRL.md), [TRL 4 acceptance matrix](docs/trl/TRL4_ACCEPTANCE_MATRIX.md) and [dated whole-product acceptance record](docs/reports/WHOLE_PRODUCT_TRL4_ACCEPTANCE_2026-12-17.md).

This software is not a medical device and is not approved to guide treatment decisions. Staging and production startup are currently blocked because application-layer PHI encryption and key management are not implemented and verified. Use synthetic/demo identifiers only; do not submit real patient information. See [Security](docs/SECURITY.md).

## Features

- Patient HLA profile and tumor-antigen expression records
- Target selection and CAR construct design
- Research response simulation and model evaluation (candidate-only model governance)
- CRS and neurotoxicity simulation outputs (currently heuristic, not validated clinical models)
- Explainability and research narrative generation with explicit evidence-status metadata
- JWT authentication, RBAC and audit trail
- Administrator-managed account creation, role changes and account deactivation/reactivation
- Owner-scoped workspace and project lifecycle, with project-level isolation for patient, CAR design, simulation, protocol, batch-job and audit records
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
make train-gse325315-cfrna
make fetch-gse200296
make qc-gse200296
make fetch-gse269379-metadata
make fetch-gse216005-metadata
make fetch-haematologica-2026-mirna-metadata
make validate-toxicity-metadata
```

This uses 52 patients after reproducing the six source-notebook exclusions and performs leave-one-patient-out internal evaluation. It is not independently externally validated, is not wired into the production API, and must not be used for clinical prediction.

The GSE325315 cfRNA count matrix, GEO metadata, authors' pinned supplementary `sample_metadata.tsv`, and the authors' normalized modeling matrix are staged in `data/real/GSE325315/`. The pipeline reconciles 91 public pseudonymous subject aliases to 91 matrix libraries and 91 GEO GSM accessions, then reconciles the authors' `_bp150x150`-suffixed sample IDs by exact terminal-suffix removal and joins the PFS event/time fields by matrix library ID. The authors' normalized matrix passes the authors-compatible pandas audit with complete 91/91 sample coverage and finite numeric values. The CellForge baseline still starts from raw GEO counts and fits TMM/log2-CPM within each training fold to keep normalization inside the validation pipeline; this is a research adaptation rather than an exact reproduction of the authors' normalized-matrix model. It preserves 64 R / 27 NR primary response labels; the distinct `response_pd_new` field is `UNK` for four records and is not substituted. The source reports 34 PFS events and 57 non-events. `make train-gse325315-cfrna` runs a fold-contained TMM/log2-CPM L1-logistic baseline on all 91 raw GEO samples, with nonzero-count prevalence filtering, variance/ANOVA feature selection and 5×5 repeated stratified CV: Cohorts 1+2 are used for discovery/model selection and Cohort 3 is held out. The first Cohort-3 result was ROC-AUC 0.616 (95% patient-bootstrap CI 0.404–0.808), balanced accuracy 0.52 and specificity 0.20, so it is not adequate for promotion. This is a same-institution patient-cohort holdout, not multi-site external validation; the model remains research-only and is not connected to production inference. No survival model is fitted yet. See [the GSE325315 cfRNA workflow](docs/real-data/GSE325315_CF_RNA_BASELINE.md).

GSE290722 is an independent longitudinal PBMC single-cell/TCR response-research candidate. `python scripts/download_geo290722.py` downloads the public Series Matrix and per-cell author metadata, then downloads only baseline Leukapheresis RNA sample headers to join exact `Cell.id` values to GSM filenames and their P# aliases. Only baseline-matched cells enter the patient-level manifest; post-infusion cells are excluded from pre-infusion signature transfer. Its labels are `LtR=long-term responder`, `R=relapsed`, `NR=non-responder`; `R` must not be interpreted as responder. The intake does not train a model or claim external validation. Full raw FASTQ remains under a Kite Pharma data-use agreement.

The independent GSE273170 PBMC/CITE-seq candidate is audited by `python scripts/download_geo273170.py`. The current workflow checks the public GEO Series Matrix, pseudonymous CAR sample aliases, modality/timepoint annotations and supplementary archive integrity without extracting or training on patient-level data. Its 50-patient Blood cohort is a separate PBMC research track, not a cfRNA validation cohort; outcome mapping and patient-level cross-study overlap review remain mandatory.

The Haematologica 2026 plasma-miRNA candidate has a reproducible metadata-only intake command (`make fetch-haematologica-2026-mirna-metadata`). It audits 61 public NCBI BioSample records and writes a pseudonymized manifest plus SHA-256-bound audit report. The article's clinical analysis includes 53 patients, so eight SRA patient codes remain unreconciled; expression-matrix construction and training are intentionally blocked. This small-RNA assay is kept separate from mRNA cfRNA. [Publication](https://haematologica.org/article/view/14143).

The GSE200296 CD22 CAR-T NanoString cohort is staged: 43 RCC samples, a 794-probe unnormalized raw-count matrix, SHA-256 provenance and descriptive QC. The 40:3 CRS/no-CRS balance is too imbalanced for a stand-alone clinical predictor; the cohort is exploratory only. Re-acquire with `make fetch-gse200296`; `make qc-gse200296` generates descriptive raw-count and instrument-attribute summaries without interpreting clinical labels or training a model.

See:
- [Real-data pipeline and cohort restrictions](docs/real-data/CELLFORGE_REAL_DATA_PIPELINE.md)
- [Real cohort registry](data/real/candidate_studies.json)
- [Immutable file manifest](data/real/manifest.json)

## API and operations

- API Docs: http://localhost:8000/docs
- Dashboard: http://localhost:8000/dashboard/

### Dashboard access

1. Open the dashboard from the same origin as the API.
2. Sign in with an account created through `POST /api/v1/auth/register` or the bootstrap account configured by the operator.
3. The access token is held only in page memory and cleared when you sign out or reload.
4. Read-only cohort and validation views require the viewer role; profile creation and simulation actions require clinician-level permission or higher.
5. Administrators can create accounts, assign roles and deactivate/reactivate accounts from the User administration panel. Deactivated accounts cannot log in or continue using an earlier bearer token.
6. Clinician-level users can create and manage owner-scoped workspaces and projects; administrators can inspect all workspaces and projects.
7. Select an active project before creating synthetic patient profiles, CAR designs, simulations, protocols or batch tasks. Authenticated APIs enforce project ownership; object keys are namespaced by project.
8. Use synthetic demo identifiers only. Do not enter real patient identifiers or PHI; application-layer PHI encryption and a production PHI workflow have not been established.

The dashboard intentionally fixes its API base to the same-origin `/api/v1` path; it does not allow a user-entered API origin to receive bearer credentials.
- Metrics: http://localhost:8000/metrics
- MinIO: http://localhost:9001

## TRL-5 readiness dashboard

The authenticated dashboard includes a five-gate TRL-5 evidence panel at `/dashboard/`. It reads the aggregate register through `GET /api/v1/ml/research/trl5/readiness`. The current evidence-based decision remains **whole-product TRL 4 accepted; TRL 5 not accepted**. The report does not imply clinical validation or PHI deployment authorization. See [the dated gate execution report](docs/reports/TRL5_GATE_EXECUTION_2026-12-17.md) and [the research-user pilot protocol](docs/trl/TRL5_RESEARCH_USER_PILOT_PROTOCOL.md).

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Infrastructure](docs/INFRASTRUCTURE.md)
- [Security and PHI deployment boundary](docs/SECURITY.md)
- [TRL assessment](docs/TRL.md)
- [TRL 4 acceptance matrix — current milestone](docs/trl/TRL4_ACCEPTANCE_MATRIX.md)
- [TRL 5 acceptance matrix — subsequent milestone](docs/trl/TRL5_ACCEPTANCE_MATRIX.md)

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
- `GET /api/v1/ml/research/cohorts/GSE325315/validation` — read aggregate holdout metrics and provenance only; no patient-level predictions are returned.

These are read-only, research-only endpoints. They do not expose patient-level rows or make clinical predictions.

### Research-use status of legacy simulation endpoints

The current response endpoint uses either a development model bundle or a rule-based fallback; it is not independently validated for patient-level clinical prediction. CRS grade is generated by a randomized heuristic and neurotoxicity risk is a fixed heuristic value, not a trained toxicity model. API responses expose `response_evidence_status`, `toxicity_evidence_status`, `clinical_use=false` and an explicit restriction.

The CAR-T process-plan endpoint returns an illustrative workflow template, not a controlled GMP batch record or manufacturing release protocol. API responses expose `protocol_evidence_status`, `manufacturing_release_authorized=false` and `clinical_use=false`.

### Model release governance

The legacy response model has been demoted to a synthetic-only candidate; there is currently no approved production model. Training creates a candidate and records source provenance. Promoting a model is blocked unless the independent validation report file is stored beside the model registry, matches its actual SHA-256, satisfies `data/models/independent_validation_report.schema.json`, and the exact model artifact is SHA-256 bound in the registry. Production inference fails closed when no approved model is available. Development/simulated mode can still load candidates for engineering demonstrations, with evidence status exposed in the response.

GSE269379 public metadata (8,661 sample rows plus 3,720 and 254 tab-delimited pool-mapping rows) and GSE216005 GEO Series Matrix metadata (22 sample records) are staged and hash-validated. The commands can reacquire these small public metadata assets; they do not download large or restricted raw single-cell data, infer patient-level toxicity outcomes, or train ICANS/ICAHT predictors. Both cohorts remain mechanistic pending endpoint reconciliation and suitable controls.

Run `make validate-toxicity-metadata` after metadata acquisition to verify the ICANS/ICAHT source hashes, extracted CSV hashes and non-clinical scope flags.

### Latest CI evidence

Historical CI snapshot (superseded by the current-head evidence below): [run 49559340906](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/49559340906) validated source commit `e5ea23893659fe4d1da1d18bfc59dde635ac490c`. At that point the product had not yet passed the later controlled-environment integration gates. The current bounded research-software product acceptance is TRL 4, as documented in [docs/TRL.md](docs/TRL.md) and [the TRL 4 acceptance matrix](docs/trl/TRL4_ACCEPTANCE_MATRIX.md). Biological predictive validity remains exploratory and is not implied by software TRL 4.

The independent validation report contract is documented in [the JSON Schema](data/models/independent_validation_report.schema.json). It requires separate training/external cohorts, zero patient overlap, prespecified acceptance criteria, performance metrics with 95% confidence intervals, and data/code provenance hashes.


## Additional research-only toxicity engineering (2026-12-17)

- A non-API T-ICAHT computation utility is available at src/barekat_cell_therapy/research/icaht.py. It operates on de-identified longitudinal platelet data and is tested for thresholds, duration, interpolation, censoring, invalid inputs and incomplete windows.
- The utility follows the public Shouval Lab README/R-code variant and exposes an unresolved discrepancy with the published table (late-window observation counts and strict versus inclusive thresholds). Hematology adjudication is required; the code is not clinical decision support.
- A seven-center, 245-patient Dutch CD19/axi-cel hematotoxicity cohort is registered as a controlled-access candidate only. No patient-level data, permission or daily platelet-series availability is claimed.


## Haradhvala/GSE197268 label guard (2026-12-17)

CellForge audits the exact-name PBMC feature overlap (14 columns) with GSE267097 but does not train or score against the 20-row derived export. The source study has three clinical categories (long-term response, relapse, non-response); the derived export reduces them to R/NR without a verified row-level mapping. A follow-up paper defines R as relapsed, while the public binary-test notebook maps R=1 without stating its clinical meaning. Until the patient-level crosswalk is reconciled, no Haradhvala AUC or validation claim is permitted.


## Additional external toxicity-cohort candidates (2026-12-17)

- The 444-patient, eight-center Cell Therapy Consortium study is listed as a candidate for late neutropenic ICAHT and overall cytopenia only. It explicitly lacked granular platelet counts and cannot validate the T-ICAHT platelet algorithm.
- A 98-patient two-center pre-infusion proteomics preprint is listed for a separate CRS/ICANS proteomics track. The reported external-test AUCs were 0.76 for CRS and 0.67 for ICANS; raw proteomics data remain request-only and have not been acquired. This is not a CellForge validation result.


## T-ICAHT source-concordance boundary (2026-12-17)

The T-ICAHT utility replicates the public Shouval Lab R-code README only; it is not an adjudicated copy of the published article's grading table. The code/article differences (early time window, threshold operators, recovery-gap handling, late observation criteria and overlapping windows) are explicitly returned and documented. A 744-patient, four-center development cohort and three external cohorts (n=599) are registered as the priority request-only validation source. No data or permissions have been received. The request checklist is docs/research/T_ICAHT_DATA_ACCESS_AND_VALIDATION_PLAN.md.


## T-ICAHT source pin and safety deviation (2026-12-17)

The T-ICAHT research utility is derived from the pinned Shouval Lab R-code README commit `138280d674cf3bc518057daae2f464b5f397ef4f`. Missing interior platelet days use the source's endpoint-mean imputation, not linear interpolation. The source calculates its preliminary late-observation count before progression censoring; CellForge deliberately applies the eligibility gate after censoring and exposes both counts. Duplicate same-day readings are rejected for reconciliation rather than silently dropped. Article-versus-code differences and these safety deviations are recorded in `docs/research/ICAHT_RESEARCH_COMPUTATION.md`.


## Automated security scan disposition (2026-12-17)

Push CI #953 and PR CI #954 both passed 9/9 jobs on `fb5ec2a`. pip-audit found no known vulnerabilities in 72 installed dependencies. Bandit reported no High/Medium findings and two retained Low notes (B404/B603) in the fixed-command internal validation runner. ZAP reported no Fail entries or High/Medium alerts; one Low timestamp alert with four instances is a documented false positive caused by public DOI suffixes. Other ZAP entries are informational 401/404/405/422/429 probe responses, authentication-request identification and `no-store` headers. The scan was unauthenticated; independent authenticated penetration testing and target-environment recovery evidence remain outstanding. See `docs/security/OWASP_BANDIT_FINDINGS_DISPOSITION_2026-12-17.md`.

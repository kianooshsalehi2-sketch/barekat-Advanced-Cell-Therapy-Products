# CellForge Model Release Governance

**Policy status:** Production model promotion disabled  
**Effective branch:** `data/real-cohort-ingestion`  
**Scope:** Research response models and the legacy synthetic CAR-T response predictor

## Decision

CellForge must keep response models in `candidate` status. No model may be promoted to production until the project has a controlled, reproducible validation pipeline that can independently recompute the reported results from source cohort data and locked patient-level predictions.

The release gate is deliberately fail-closed in both model registration and model loading. This includes a registry edited outside the application: a `production_version` entry and matching file hashes are not sufficient to activate a model while the release gate is disabled.

## Why a hash-bound JSON report is not enough

A SHA-256 digest proves that a file has not changed relative to the supplied digest. It does not prove that:

- the named cohorts contain the reported patients or endpoints;
- the training and validation cohorts are genuinely independent;
- patient overlap was checked against source-level identifiers;
- the validation threshold and acceptance criteria were fixed before evaluation;
- the reported metrics were computed from the claimed predictions and labels;
- the validation data were not used for feature selection or model tuning; or
- the model artifact being promoted is the same model that generated the reported predictions.

The current report format contains useful declarations and schema checks, but its contents are still self-attested. It is therefore not a sufficient release attestation.

## Current evidence boundary

- The GSE325315 Cohort 3 result is a patient-independent, same-institution holdout. It is not multi-site external validation. Its all-transcript baseline is weak and non-promotable (ROC-AUC 0.616; balanced accuracy 0.52; specificity 0.20).
- The prespecified GSE325315 signatures are exploratory and have broad, overlapping confidence intervals. They are not promoted.
- GSE267097 is a separate research cohort with exploratory internal evaluation; it is not evidence that the legacy synthetic response predictor has been externally validated.
- GSE248835 and the Moffitt assays are tumor-tissue evidence. Haematologica is plasma small-RNA/miRNA evidence. These assays and endpoints must not be represented as direct validation of the GSE325315 mRNA cfRNA model.
- CRS, ICANS, and ICAHT are distinct endpoints and must have separate cohort maps, labels, evaluation plans, and model registries.
- The legacy `response_predictor_v1.pkl` workflow trains on synthetic data. Its passing synthetic checks support software-behavior testing only, not biological or clinical performance.

## Input-contract separation

The current model paths are not interchangeable:

| Model/data path | Input contract | Available evidence | Permitted status |
|---|---|---|---|
| Legacy `response_predictor_v1.pkl` | Antigen-expression features, CAR efficacy/type, and HLA indicators | Synthetic training and synthetic acceptance tests | Development candidate only |
| GSE267097 research baseline | 25 numeric cell-state / immune-composition features; 52 derived patient records after the six source-notebook exclusions (38 R / 14 NR) | Leave-one-patient-out internal evaluation only | Separate research artifact |
| GSE325315 cfRNA baseline | Raw non-negative integer mRNA cfRNA counts with a fixed gene-feature order | 56-patient discovery set and 35-patient same-institution Cohort-3 holdout; all-transcript ROC-AUC 0.616 | Research candidate only |

Do not copy, rename, or coerce the GSE267097 or GSE325315 features into the legacy antigen/HLA columns. They measure different biological inputs and require their own preprocessing, serialized artifacts, endpoint definitions, validation designs, and runtime APIs. The GSE325315 Cohort-3 holdout is not a multi-site external validation cohort. The GSE267097 leave-one-patient-out results are internal to that dataset. Neither result qualifies the legacy synthetic model.

## Conditions to reopen production promotion

The release gate may be changed only after all of the following are implemented and reviewed:

1. **Model/data contract:** define the exact intended model, assay, input feature contract, target population, endpoint, timepoint, and intended research use. Do not mix the legacy synthetic feature contract with the GSE325315 cfRNA model.
2. **Source-bound cohorts:** preserve immutable source files, source URLs/accessions, licenses/access conditions, SHA-256 hashes, sample-to-patient crosswalks, inclusion/exclusion reasons, and endpoint provenance.
3. **Locked validation:** define a genuinely independent cohort and patient-overlap procedure. Freeze features, preprocessing, thresholds, and acceptance criteria before accessing validation outcomes.
4. **Recomputable evidence:** generate predictions from the exact serialized model and raw/processed validation inputs; calculate all metrics and confidence intervals in a reproducible pipeline. The release process must verify that prediction rows, labels, cohort manifests, and model artifact hashes correspond.
5. **Independent review:** require an authorized reviewer to approve the evidence package and record the reviewer, date, scope, and commit. A report field that merely says `PASS` is not reviewer approval.
6. **Runtime enforcement:** at model load time, verify the release attestation, model artifact hash, report hash, model version, feature contract, and validation scope. Reject missing, stale, mismatched, or unrecognized evidence.
7. **Safety boundary:** keep `clinical_use_authorized=false`. Production model promotion for an internal research workflow must not be interpreted as medical-device authorization, clinical validation, or permission to guide patient care.

## Required automated tests

The test suite must demonstrate that:

- training registers a candidate, never a production model;
- promotion fails even when a syntactically valid JSON report and matching hashes are supplied without a recomputable evidence package;
- a manually edited production registry cannot activate a model while the release gate is disabled;
- corrupted or mismatched model/report files fail closed; and
- production mode never falls back to development candidates.

## Current status

`PRODUCTION_MODEL_RELEASE_ENABLED = false`.

This is an intentional safety control, not a claim that model validation is complete. Re-enabling it requires a reviewed code change after the evidence pipeline and all release conditions above are satisfied.

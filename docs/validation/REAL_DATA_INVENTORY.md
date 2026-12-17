# Real-data inventory and repository-presence audit

**Audit date:** 2026-12-17  
**Scope:** Git-tracked files in the repository, not files that may exist on an untracked workstation or in an earlier runtime.  
**Refs inspected:**
- `main`: `0f0f93d8160043bff1a006e863cc6fa5597e9197`
- `fix/docker-image-build`: `8db8931febf0b83948dd13b66c7af4f745282cac`

## Finding

The initial audit found no study-level payloads in the CellForge Git tree. This has now been partially remediated: **GSE325315 raw counts and sample metadata have been restored from a pinned, MIT-licensed upstream repository commit and SHA-256 recorded**. GSE267097, GSE197268 and GSE200296 payloads are still not tracked here and remain marked `data_in_repository: false`.

## Dataset status

| Accession | What the inventory says | Current Git presence | Permitted next step |
|---|---|---:|---|
| GSE325315 | 91-patient pre-infusion plasma cfRNA study; Cohort 3 is a 35-patient same-study holdout | **Raw counts + sample metadata + multisource metadata now tracked** | SHA-256 recorded; CI checks 91/91 sample alignment, cohort counts and raw count matrix integrity. CellForge replication and multi-site validation remain pending |
| GSE267097 | Published 57-patient DLBCL cohort; external feature CSV URL; historical staging count of 58 rows conflicts with the reported cohort and requires reconciliation | **No feature file tracked** | Retrieve the cited source CSV, hash it, reconcile 57-versus-58 patients and source exclusions; retain research-only status |
| GSE197268 | 32-patient LBCL study; external derived feature CSV; historical 20-row staged count | **No derived file tracked** | Retrieve and hash the source file; resolve patient mapping and durable-response/relapse/non-response labels before any evaluation |
| GSE200296 | 43 CD22 CAR-T product samples; inventory lists RCC files and a raw-count matrix; 40 CRS versus 3 no-CRS | **No payload files tracked** | Restore archive, per-sample RCC files and metadata; recompute hashes; complete patient/product/CRS reconciliation; keep exploratory-only due to class imbalance |
| GSE248835 | 256 ZUMA-7 pretreatment tumor NanoString samples (axi-cel and standard-of-care arms) | No payload tracked | Sample-level treatment-arm and endpoint reconciliation; orthogonal tumor-signature analysis only |
| GSE153437 | 25 pretreatment Moffitt tumor RNA-seq samples | No payload tracked | Small independent-center orthogonal validation only; preserve insufficient-follow-up and source neurotoxicity labels |
| GSE153438 | 36 pretreatment Moffitt tumor NanoString samples, related to GSE153437 | No payload tracked | Resolve patient overlap with GSE153437 before treating either assay as independent |
| GSE269379 | Metadata inventory for a mechanistic series | No payload tracked | Mechanistic use only after sample/patient mapping |
| GSE216005 | Series metadata candidate | No payload tracked | Mechanistic use only after endpoint mapping |
| JCI207142-WRS | 41-patient, three-center post-infusion WRS biomarker candidate | No patient-level supplement tracked | Post-infusion toxicity-monitoring research only after supplement extraction; not a pre-infusion response marker |
| GSE307356 | In-vitro mechanistic candidate | No payload tracked | Mechanistic context only |
| GSE283351 | Small-sample exploratory candidate | No payload tracked | Exploratory only |
| Haematologica-2026-miRNA-53 | 53-patient plasma miRNA publication candidate | No patient-level supplement tracked | Extract and audit supplement; keep separate from mRNA cfRNA assays |

## Important interpretation

- An external download URL is not the same as a dataset file committed to this repository.
- A recorded byte count or SHA-256 value is not proof that the corresponding file exists in the current Git revision.
- Historical sample counts and model metrics are not considered reproducible evidence until the exact source payload, code, environment and report are available together.
- GSE325315 Cohort 3 is a same-study/same-institution holdout, not multi-site external validation. Its earlier recorded performance must not be used as evidence of clinical validity.
- These research datasets do not validate the current synthetic CAR-response generator, nor do they establish clinical usefulness of the product.

## GSE325315 ingestion status (2026-12-17)

CellForge now tracks the GSE325315 raw count matrix and both author metadata tables under `data/real/GSE325315/`. The source is pinned to `conorloy/cfRNA_CAR_T@d77d13bd58171b93383536d457bae50777a0755e`. The MIT notice and source attribution are retained in the dataset directory. SHA-256 values are stored in `candidate_studies.json` and checked by the manifest audit.

The dataset QC command `python scripts/audit_gse325315.py --repo-root .` checks matrix dimensions, count validity, one-to-one sample alignment, 91 sample records, source response labels, Cohort 1/2/3 counts (28/28/35), and consistency with the cfRNA subset of the multisource metadata. The test is intentionally separate from the current CellForge response model. It does not assert clinical validity or multi-site external validation.

## Automated control

`scripts/audit_dataset_manifest.py` compares every repository-relative `data/` path in `candidate_studies.json` with actual files in the checked-out Git tree. It fails on:
- `data_in_repository: true` with no tracked payload or with missing declared files;
- `data_in_repository: false` while a declared local payload is present;
- SHA-256 mismatch for any present file that has a recorded digest;
- unsafe paths that resolve outside the repository.

CI runs this check on every push and pull request. The flag now has a strict meaning: the payload must actually be present in the audited Git revision.

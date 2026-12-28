# P0-01 — Real-data compatibility with CellForge v2

**Product:** CellForge  
**Assessment date:** 2026-12-17  
**Branch:** `security/stage-9-hardening`  
**Scope:** response-model input compatibility and real-data acquisition plan  
**Status:** separate GSE325315 cfRNA research baseline implemented and CI-validated on 2026-12-17; direct v2-compatible patient-level validation remains blocked.

---

## 1. Decision

**No public patient-level dataset identified in this review contains the complete current CellForge v2 input contract as one coherent, assay-matched cohort.**

The current v2 schema combines:

- eight tumor-antigen expression fields (HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1, CEA), represented as percentage values;
- two HLA allele dosage fields (HLA-A*02:01 and HLA-DRB1*01:01);
- a generic CARv1/CARv2/CARv3 category converted into hard-coded efficacy values;
- derived maximum-antigen and CAR-efficacy interaction features.

A dataset is not compatible just because it is CAR-T related, contains gene expression, or reports HLA in a different context. For a direct v2 validation claim, all model-required features must be measured for the same patients at the correct pre-treatment timepoint, mapped to the relevant CAR product/target, and paired with an independently defined response endpoint.

The existing GSE267097 / Haradhvala PBMC cohorts are not compatible with this contract. They remain a separate immune-cell-composition/pathway research baseline and must never be passed into the v2 trainer by feature renaming or synthetic imputation.

## 2. Scientific schema audit: HLA is not a generic CAR-recognition feature

For conventional antibody-derived CARs, target recognition is generally mediated through binding to native cell-surface antigens and is independent of MHC/HLA peptide presentation. HLA restriction is a defining feature of TCR-mediated recognition, not ordinary CAR surface-antigen recognition.

Therefore, the current v2 practice of adding a positive response-probability boost for HLA-A*02:01 and HLA-DRB1*01:01 is not supported as a general CAR antigen-recognition mechanism by the current code or evidence. The HLA fields must not be interpreted as validated response biomarkers.

Before those fields are reused, the project must make an explicit mechanistic choice:

1. **Conventional surface-antigen CAR track:** HLA is excluded from the direct CAR-recognition feature set unless a separately specified and evidenced host/allogeneic mechanism is intended.
2. **HLA-restricted TCR or TCR-mimic receptor track:** HLA genotype and peptide-HLA target definition may be relevant, but this is a distinct product class and requires its own assay and model.
3. **Allogeneic cell-product compatibility track:** donor/recipient HLA may be relevant to host rejection or graft-versus-host risks, but that is a different endpoint and must not be folded into tumor-antigen recognition.

The generic CARv1/v2/v3 simulator labels and fixed efficacy constants are not real product metadata. A defensible model needs actual target specificity and product/construct identity, with any relevant binder/construct variables measured or explicitly excluded.

A second schema defect is the use of `max_expression` across eight unrelated tumor antigens. For a conventional **single-target** CAR, the cognate target antigen is the direct recognition feature; the maximum of HER2, EGFR, PD-L1, CD19, CD20, BCMA, MUC1 and CEA can be driven by an antigen the CAR does not recognize. Other antigen measurements may be prespecified exploratory covariates (for example, an escape phenotype), but must not be treated as interchangeable targets or collapsed into one maximum. For a multi-target CAR, only the antigens actually recognized by that construct belong in its target-feature contract. This is a model-design problem, not something that can be solved by collecting or imputing all eight fields.

**Recommended successor:** retire v2 from clinical-development claims and create versioned target/construct-specific models. For conventional surface-antigen CARs, use assay-calibrated cognate antigen density, actual product/construct identity, disease indication, correctly timed sample metadata and prespecified outcomes. Exclude generic HLA genotype unless a distinct TCR-mimic or allogeneic endpoint is being modelled. Train only on authorized patient-level data and freeze an independent cohort before evaluation.

**Required code disposition:** keep the existing v2 artifact `research_only`; do not promote it or report it as clinically validated. A future feature-schema revision must be versioned as a new model, not silently relabel v2.

## 3. Dataset screening result

| Dataset / route | Evidence available | Fit to current v2 | Decision |
|---|---|---|---|
| GSE267097 | PBMC / infusion-product single-cell-derived immune-cell features, response labels | No eight-antigen surface panel or v2 HLA dosage matrix | Separate PBMC baseline only |
| GSE197268 / Haradhvala | PBMC immune-cell abundances and pathway scores | No v2 feature contract; label/identity reconciliation still limited | Separate exploratory PBMC baseline only |
| GSE325315 | 91 axi-cel-treated LBCL patients; pre-infusion plasma cfRNA; response and clinical metadata; 3 cohorts | No HLA genotype or calibrated surface antigen density | Separate cfRNA response model; selected for executable real-data research path |
| 2026 CD19-expression LBCL cohort | n=301; pre-treatment CD19 measured by flow cytometry, IHC and RNA-seq; genomic supplements include CD19 alterations/copy number | Strong single-target CD19 evidence, but not all eight v2 antigen values or full v2 HLA/product feature schema | Priority source for a CD19-specific model; request/verify patient-level crosswalk and raw quantitative data |
| 2025 calibrated multi-antigen flow cohort | n=116; calibrated CD19/CD20/CD22 molecules per cell by BD Quantibrite; 74 patients in reported pre-treatment outcome analysis | Closer tumor-antigen assay overlap, but five v2 antigens and HLA are absent; 134 biopsies include repeated samples; potential overlap with 2026 n=301 cohort unknown | Priority controlled-access route for a three-antigen research model, not v2 validation |
| 2026 BCMA expression cohort | n=76 RRMM patients; baseline measures n=70; normalized BCMA flow MFI and IHC H-score; Stanford single-center | BCMA-only, assay modalities discordant, no full v2 panel or HLA | Separate BCMA-specific model route; author request required; not independent external validation |
| 2026 multi-trial CAR-T product phenotype study | 580-patient axi-cel discovery cohort and independent 203-patient validation cohort; flow-cytometry product phenotypes and clinical outcomes | Strong product-phenotype/response resource, not direct tumor-antigen/HLA v2 data | Priority controlled-access request for a separate product-phenotype model |
| GSE273170 / linked dbGaP study | 50 LBCL axi-cel patients with serial blood/infusion-product single-cell RNA/TCR profiling; controlled raw-data route | Does not establish calibrated target-antigen surface density or v2 HLA contract | Separate immune-state / product-state research route |
| EBMT CAR-T Registry | Multicentre clinical registry with longitudinal efficacy and safety information; access via approved research proposals and governance | Potentially useful for outcomes/endpoints and product/site metadata; does not guarantee v2 assay features | Controlled-access pathway; access not yet granted |
| GSE200296 | CD22 CAR-T product NanoString; 40 CRS vs 3 no-CRS in current candidate catalog | Not response-v2 compatible; severe class imbalance for stand-alone CRS classifier | Exploratory mechanistic support only |
| GSE269379 | Small CSF/ICANS mechanistic dataset | No suitable CAR-T-treated no-ICANS control cohort | Mechanistic only |
| GSE216005 | Small bone-marrow sample set / cytopenia mechanism | Patient-level ICAHT endpoint and time mapping incomplete | Mechanistic only until endpoint audit |
| ImmunoCAR Atlas | Curated multi-study single-cell CAR-T resource | Heterogeneous assays/indications; does not guarantee exact v2 variables | Discovery and hypothesis generation, not automatic v2 validation |

### Priority source 1 — GSE325315 (separate cfRNA baseline)

The source repository `conorloy/cfRNA_CAR_T` is pinned to commit `d77d13bd58171b93383536d457bae50777a0755e`.

The author metadata lists:

- Cohort 1: 28 samples, 17 responders / 11 non-responders, timepoint near leukapheresis;
- Cohort 2: 28 samples, 22 responders / 6 non-responders, pre-lymphodepletion;
- Cohort 3: 35 samples, 25 responders / 10 non-responders, pre-lymphodepletion.

The planned CellForge evaluation trains on Cohorts 1+2 and locks Cohort 3. A Cohort-2-only sensitivity analysis is also run because Cohort 1 and Cohort 2 have different collection timepoints. This is a within-study locked holdout and must not be called a multi-centre external validation.

A new script was added:

`scripts/validate_gse325315_cfrna_candidate.py`

It downloads the public raw count matrix and metadata into a temporary directory, validates the pinned metadata SHA-256, exact 91-sample match, 60,708 gene rows, response labels, cohort membership, non-negative integer counts and author-specified LN/FMCA/TEX gene sets. It fits an exploratory L1 logistic model with train-only inner CV and reports holdout AUC, stratified bootstrap interval, sensitivity, specificity, balanced accuracy and Brier score. It writes a source manifest and research-only evaluation report; raw patient-level matrices are not committed.

This is a distinct cfRNA research model. cfRNA is not HLA genotype and is not calibrated cell-surface antigen density. It cannot be used to train, validate, or replace CellForge v2.

### Priority source 2 — CD19-specific quantitative tumor antigen cohort

The 2026 *Blood Cancer Discovery* study reports an overall 301-patient LBCL cohort treated with CD19-directed CAR-T and centralized pre-treatment assessment using flow cytometry (FC), IHC and RNA-seq. The public processed genomic supplementary data are smaller than the overall cohort:

- RNA-seq: 144 sample records from 127 patients; 127 samples from 113 unique patients were included in the analyses.
- WES: 145 sample records from 110 patients; 117 samples from 89 unique patients were included in the analyses.
- Public supplements include RNA-seq count matrices and sample-level CD19 mutation/copy-number tables.
- The paper says other supporting data are available from the corresponding author on reasonable request and institutional approval. Therefore the full patient-level quantitative FC/IHC values, and any required clinical outcome/sample crosswalk not in the public supplements, must not be assumed public.
- GSE182434 is one of the external/reference single-cell resources used for deconvolution; it is not the 301-patient CAR-T outcome cohort.

This is the most relevant identified public/author-request route for a **CD19-specific** tumor-antigen research model. It does not provide the full eight-antigen panel in the present v2 schema. RNA-seq values are transcript abundance, not calibrated CD19 surface density; FC, IHC and RNA-seq must remain separate modalities until a prespecified calibration study supports conversion. The study's result that FC CD19 groups were associated with 1-year PFS is population-level evidence, not proof that all underlying individual-level paired measurements are accessible.

**Access status and next technical task:** public genomic supplements are identified, but a patient-level matrix-to-sample-to-outcome crosswalk and permission audit have not been completed in CellForge. An eligible institutional researcher should request the quantitative FC/IHC data and missing crosswalk from the corresponding author. Until that is provided and audited, this source is a priority acquisition path, not an accepted model-training dataset.

### Priority source 3 — multicentre product phenotype / outcome cohort

The 2026 Nature Medicine multi-trial study analyzed 580 axi-cel-treated patients and reported an independent 203-patient validation cohort. It includes flow-cytometry-derived CAR-T product phenotype variables and long-term clinical outcomes.

The publication states that anonymized individual patient data may be requested by qualified external researchers. The request requires a CV, non-conflict declaration and a proposal that includes a statistician. Data provision is discretionary and subject to availability and intended use.

This is not a direct v2 input dataset. It is, however, a strong controlled-access path for a separate CAR-T product-phenotype response model.

### Controlled route — EBMT Registry

EBMT states that CAR-T research proposals can be submitted to relevant Working Parties or the GoCART Coalition. If approved, study teams may gain access to data from their centre and, depending on the proposal, other centres/registry data. Registry access and patient-level sharing remain subject to EBMT processes, participating-centre conditions, applicable informed consent, data protection and ethics requirements. This plan records a route to apply; it does not claim that access has been granted.

### Measured GSE325315 result (version-aware current-head CI)

The data pipeline has now passed an execution using the scikit-learn 1.10-compatible L1 solver configuration. This run supersedes the earlier first-run metrics recorded in the initial summary.

- CI run: [50064642711](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50064642711)
- Product commit evaluated: `c94d8978c0b3c935892b4a2599957dac1579cd83`
- GSE325315 job: **success**.
- Lint and unit tests: **success**.
- Data leakage/provenance audit: **success**.
- TRL software harness: **success**.
- Existing PBMC real-cohort pipeline: **success**.
- Security workflow: **success**.
- Docker Compose job was still in progress at the time of this P0-01 evidence snapshot; do not treat this P0 dataset job result as a completed overall CI run.
- Exact source data audit: 91 sample records, 60,708 gene rows, exact one-to-one sample-set match, nonnegative finite integer counts and expected cohort labels/timepoints.
- Raw matrix SHA-256: `7e2e0f336dbdb6cc4571444d179e6e67a6ff2b1880b73e7a4b4233a0e1b9b26a`.
- Artifact: [GSE325315 evidence artifact 17121263110](https://github.com/kianooshsalehi2-sketch/barekat-Advanced-Cell-Therapy-Products/actions/runs/50064642711/artifacts/17121263110), ZIP SHA-256 `2061aa030e4203bb23ef24c52d416f702b687c2e17f4c7884b83dd1010852a6c`.
- Machine-readable result: `data/real/GSE325315/research_baseline_summary.json`.

| Signature / split | Train n | Holdout n | AUC | Bootstrap 95% CI | Sensitivity | Specificity | Balanced accuracy | Brier | Prevalence Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| LN, Cohorts 1+2 → 3 | 56 | 35 | 0.768 | 0.544–0.952 | 0.92 | 0.70 | 0.81 | 0.1608 | 0.2044 |
| LN, Cohort 2 → 3 | 28 | 35 | 0.748 | 0.516–0.952 | 0.80 | 0.50 | 0.65 | 0.1680 | 0.2092 |
| FMAC, Cohorts 1+2 → 3 | 56 | 35 | 0.744 | 0.544–0.9161 | 0.68 | 0.60 | 0.64 | 0.2068 | 0.2044 |
| FMAC, Cohort 2 → 3 | 28 | 35 | 0.676 | 0.4799–0.852 | 0.64 | 0.40 | 0.52 | 0.2323 | 0.2092 |
| TEX, Cohorts 1+2 → 3 | 56 | 35 | 0.532 | 0.3119–0.740 | 0.84 | 0.20 | 0.52 | 0.2864 | 0.2044 |
| TEX, Cohort 2 → 3 | 28 | 35 | 0.480 | 0.264–0.700 | 0.68 | 0.30 | 0.49 | 0.2664 | 0.2092 |

**Interpretation:** LN had the highest observed locked-holdout AUC; its confidence interval is wide despite a lower Brier score than the training-prevalence baseline in this execution. This is not a full calibration assessment. FMAC is weaker and its Brier scores are close to or worse than the prevalence baseline. TEX is near chance. The holdout has only 35 patients, and Cohort 3 is a within-study holdout, not proof of multi-centre external validity.

## 4. Implemented safeguards

- Existing compatibility regression tests continue to reject PBMC feature families as v2 inputs.
- The current model registry remains `production_version: null`, with v2 marked `research_only`.
- The new cfRNA workflow is a separate assay-specific pipeline; it does not alter the v2 feature schema or model registry.
- Raw GSE325315 files are fetched at CI runtime into a temporary folder. No raw matrix or direct patient data are added to Git.
- The new CI job uploads only sanitized manifests and aggregate evaluation results.
- The new workflow is labelled research-only and includes explicit non-claims in its output.

## 5. Outstanding items / external dependencies

| Item | Owner/action | Status |
|---|---|---|
| Run and inspect the new GSE325315 CI evaluation | CellForge engineering | Completed; version-aware CI run 50064642711 job successful; current metrics and artifact digest committed |
| Audit public CD19 study supplements and exact per-patient mapping | CellForge engineering | Pending |
| Request additional CD19 quantitative flow/IHC data | Corresponding author / institution | External approval required |
| Prepare and submit Kite IPD request for the 580/203 cohort | Qualified researcher and statistician | Package preparation possible; submission/approval external |
| Submit EBMT Working Party / GoCART proposal | Eligible centre/research collaborators | External proposal and acceptance required |
| Obtain exact compatible HLA + multi-antigen data for v2, if v2 is retained | Data-generating centre / study sponsor | Not yet identified |
| Revisit HLA feature rationale and generic CAR efficacy constants | Scientific/model owner | Required before any v2 successor model |
| Any clinical predictive claim | Independent scientific/clinical validation | Not established; prohibited by current governance |

## 6. Gate decision

**P0-01 direct v2 compatibility: NOT CLOSED.** No source identified so far supplies all v2 features with a coherent patient-level timepoint, product mapping and outcome.

**P0-01 fallback deliverable: IMPLEMENTED AND CI-VALIDATED.** A separate GSE325315 cfRNA research baseline has been added with raw-data download, integrity checks, a locked within-study holdout, a timepoint-matched sensitivity analysis and research-only reporting. Aggregate measured results and source fingerprints are committed in `data/real/GSE325315/research_baseline_summary.json`.

This closes the immediate engineering gap of having no executable real-data path, but it does not validate v2 and does not resolve the need for external approvals or a compatible data source. Keep v2 `research_only` until the scientific schema and data requirements are met.

## 7. Source references

- Loy et al., *Cell Reports Medicine* (2026), DOI: 10.1016/j.xcrm.2026.103176; GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315; source repository: https://github.com/conorloy/cfRNA_CAR_T
- Corona et al., *Blood Cancer Discovery* (2026), DOI: 10.1158/2643-3230.BCD-25-0501; https://pubmed.ncbi.nlm.nih.gov/42671910/
- Budka et al., *Nature Medicine* (2026), DOI: 10.1038/s41591-026-04707-w; https://www.nature.com/articles/s41591-026-04707-w
- EBMT CAR-T Data Collection Initiative and research-proposal FAQs: https://www.ebmt.org/registry/ebmt-car-t-data-collection-initiative and https://www.ebmt.org/registry/ebmt-car-t-data-collection-initiative-faqs
- CAR vs TCR antigen-recognition mechanism: https://pmc.ncbi.nlm.nih.gov/articles/PMC4877620/

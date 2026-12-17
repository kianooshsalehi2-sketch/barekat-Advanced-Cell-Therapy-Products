# Stage 11 — Real-data integration, provenance, and compatibility gates

## Decision summary

**Selected primary research dataset:** GEO GSE267097 (AmitLab CAR_T author-derived patient feature table). It is the strongest overlap for the current separate PBMC response research baseline because it is pretreatment peripheral-blood immune-cell composition with CAR-T response labels in a DLBCL cohort. **Selected external candidate:** Haradhvala-derived GSE197268 feature tables. It is not accepted as a production-grade external validation until response-label mapping and cross-study canonical patient identity reconciliation are completed.

This selection is an assay/endpoint overlap decision for a *separate research baseline*, not a claim that either dataset directly matches CellForge v2.

## Dataset evidence and restrictions

### GSE267097 — primary

- GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE267097
- Paper: Gurevich-Shapiro et al., Cancer Research 2025, DOI 10.1158/0008-5472.CAN-25-3596.
- Author-derived feature table source: https://raw.githubusercontent.com/AmitLab/CAR_T/main/data/250126_Features_for_model.csv
- Source repository: https://github.com/AmitLab/CAR_T
- The repository's research pipeline excludes source-notebook low-quality IDs Poc-6 through Poc-11, checks patient uniqueness and binary labels, and applies complete-case filtering. Existing report documents 51 patient-level records after filtering (37 responders, 14 non-responders); retain the original table's discrepancy against publication-reported cohort counts and document it in every report.
- The author-derived feature schema consists of immune-cell composition/ratios and a pathway feature, not direct tumor-antigen surface density or HLA genotype.
- Rights decision: a clear license for redistribution of this author-derived CSV was not found in the source repository at review. Therefore the research runner downloads the file transiently, records source URL, byte count and SHA-256, and does not commit the source CSV into this repository. This is a conservative rights posture, not a legal opinion.

### Haradhvala — external candidate

- GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE197268
- Paper: Nature Medicine 2022, DOI 10.1038/s41591-022-01959-0.
- HCA Data Explorer project page identifies CC BY 4.0 for data exported/downloaded through HCA: https://explore.data.humancellatlas.org/projects/c0d82ef2-1504-4ef0-9e5e-d8a13e45fdec
- GEO states raw sequencing is controlled access (dbGaP); do not download or use controlled-access raw files without authorization. The current research baseline relies on author-derived public feature tables from AmitLab/CAR_T, not controlled raw GEO reads.
- The derived baseline is 20 records (10 R / 10 NR). It remains quarantined for independent-validation claims until the binary label reduction, source patient mapping, product coding and duplicate/overlap assessment are reviewed. Zero exact alias collisions are not proof of independent patient cohorts.
- Rights decision: the source author's derived CSV repository did not provide an explicit redistribution license at review; no raw derived CSV is committed.

## Compatibility with CellForge v2

The v2 response estimator requires the pre-treatment schema from `src/barekat_cell_therapy/ml/data_audit.py`: antigen-expression columns, CAR_Type (mapped to CAR efficacy), HLA_A_0201, HLA_DRB1_0101, and its engineered max-expression / efficacy interaction features. The GSE267097 and Haradhvala tables instead measure PBMC immune-cell abundance, cell-group composition, and pathway scores.

**The feature schemas are incompatible.** Do not:
- append these PBMC columns to the v2 training table as if they were measured antigen/HLA values;
- fill unavailable HLA/antigen values with zero and treat that as observed biological data;
- concatenate the cohorts into a single training/evaluation pool;
- report this separate baseline as direct external validation of v2 or of CRS, ICANS, or ICAHT outputs.

The existing pipeline therefore fits/evaluates a separately labeled research baseline with patient-grouped nested CV on GSE267097 and a separate Haradhvala external evaluation. v2 remains locked to research_only; clinical_use and treatment_decision_support remain false.

## Standardized download, provenance and output

The reproducible runner `scripts/validate_real_immune_cohort.py`:
1. downloads four input CSVs into a temporary workspace (not source-controlled);
2. stores each input with a stable descriptive filename inside that temporary workspace;
3. calculates SHA-256 and exact byte count for every source input;
4. validates source schemas, response label mapping, missing/duplicate patient identifiers, one-to-one feature/label alignment and patient-grouped splits;
5. runs nested stratified patient-grouped CV on the primary cohort and evaluates the external cohort without fitting on it;
6. writes `real_cohort_report.json` and `REAL_COHORT_REPORT.md` under the requested evidence directory, including source URLs, hashes, sample counts, metrics, and non-claims.

Run:
```bash
python scripts/validate_real_immune_cohort.py --out-dir real-cohort-evidence
```

The CI job uploads this report as an evidence artifact. Input CSVs are not committed because redistribution terms are not verified. The download workspace is accession-organized (created transiently under the temporary run directory):

- `data/real/GSE267097/processed/250126_Features_for_model.csv`
- `data/real/GSE197268/derived/haradhvala_cell_type_abundance_by_response.csv`
- `data/real/GSE197268/derived/Haradhvala_cell_group_abundance_by_response.csv`
- `data/real/GSE197268/derived/Myeloid_Modulescore_all_pathways5genes.csv`

Each manifest entry records both the canonical relative path and the original source URL, byte count and SHA-256. Only metadata extracts, source inventories, licenses/terms records, SHA manifests, and explicitly redistribution-cleared data should be committed; raw/derived input CSVs are transient until their redistribution rights are confirmed.

## Quality gates and acceptance

- Source URL and source accession are explicit.
- Source byte size and SHA-256 are calculated at runtime.
- Data label values are mapped explicitly; unknown labels fail closed.
- Patient ID blanks and duplicate IDs fail closed within each cohort.
- Primary feature/label pairs are one-to-one; nested CV groups by patient and asserts zero train/test patient overlap.
- External cohort is not used to fit/tune the primary model.
- Source cohort overlap is explicitly reported as **not verified** where source identifiers cannot be canonicalized.
- Real PBMC feature schema is tested as incompatible with the v2 HLA/antigen schema.
- The report states clinical-use and direct-v2-validation claims are not supported.

## Limitations remaining

The run is reproducible and source-hashed, but dataset rights remain restricted to transient research use pending formal license clarification. Haradhvala binary-label semantics and cross-study patient identity remain unresolved. Neither dataset directly validates the CellForge v2 HLA/antigen model or safety endpoints. These limitations are release gates, not silently waived assumptions.

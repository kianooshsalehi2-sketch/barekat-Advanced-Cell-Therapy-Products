# Stage 11 — public tumor cohort selection: GSE248835

## Decision

Use GSE248835 as the lead public dataset for a new, orthogonal, pretreatment tumor-transcriptomic CAR-T research track. It is closer to CellForge's response and target-biology scope than the PBMC-only cohorts already present. It is not a drop-in replacement for the legacy v2 training matrix.

The NCBI GEO series describes 256 pretreatment tumor biopsies from ZUMA-7: 134 from the axi-cel arm and 122 from the standard-of-care arm, profiled with the NanoString Human PanCancer IO360 and Lymphoma Subtyping Test. Its sample records include EFS time/event, duration-of-response time/event, grade 3+ CRS and grade 3+ neurotoxicity annotations.

## Compatibility assessment

| Model requirement | GSE248835 content | Assessment |
|---|---|---|
| Pretreatment tumor context | Pretreatment tumor biopsies | Direct overlap |
| CAR-T-treated population | Axi-cel arm, n=134 | Direct overlap for a separate CAR-T track |
| Standard-of-care comparator | SOC arm, n=122 | Comparator only; never pool into CAR-T response training |
| Tumor antigen biology | 817 NanoString RNA-expression features, including CD19 transcript context | Partial/orthogonal overlap |
| Surface-antigen percentage | Not supplied as calibrated flow-cytometry percentage | Missing |
| HLA-A*02:01 dosage | Not supplied | Missing |
| HLA-DRB1*01:01 dosage | Not supplied | Missing |
| Clinical endpoint | EFS and duration-of-response time/event; grade 3+ CRS/NE | Time-to-event and separate toxicity endpoints; preserve source definitions |
| Direct v2 feature contract | Eight surface antigen percentages + two HLA dosage inputs | Incompatible |

Therefore no expression value may be converted into a surface-protein percentage, and no HLA dosage may be inferred or zero-filled. The current v2 model must not be trained or evaluated on this matrix.

## Why this dataset was selected over existing data

- GSE267097 is a useful CAR-T PBMC/infusion-product research cohort, but it does not provide the required tumor surface-antigen panel or patient HLA dosage.
- GSE197268/Haradhvala is an immune-cell abundance/pathway-derived cohort and is not schema-matched to v2.
- A 301-patient LBCL report describes quantitative pretreatment tumor CD19 flow measurements, which would be more assay-aligned, but the article's data-availability statement limits individual-patient data access to request/approval; it is not an openly downloadable patient-level matrix.
- GSE153437/GSE153438 are additional pretreatment tumor assay candidates from one Moffitt super-series; they require sample-level endpoint and patient-overlap audit before being treated as an independent cohort.

## Pipeline and reproducibility

Run:

    python scripts/ingest_gse248835_tumor_nano.py --data-dir data/real/GSE248835 --out-dir gse248835-evidence

The pipeline downloads the GEO series matrix and GPL33963 platform annotation, checks sample and feature counts, validates arm allocation, checks sample-matrix order and feature-ID mapping, and creates:
- raw source files under data/real/GSE248835/raw/
- normalized expression matrix under data/real/GSE248835/processed/
- one-row-per-sample metadata under data/real/GSE248835/processed/
- platform feature annotation under data/real/GSE248835/processed/
- SHA-256 fingerprints and an intake report under gse248835-evidence/

The CI job runs this intake on the active branch and uploads the audit manifest. The input files are not committed to Git because GEO reports the GPL33963 distribution as custom-commercial and the applicable redistribution/platform terms have not been independently cleared.

## Acceptance criteria

The intake is accepted only when CI confirms all of the following:
1. 256 unique GSM samples are present.
2. 817 unique expression features are present.
3. Arm counts reconcile to 134 axi-cel and 122 SOC samples.
4. Sample metadata order and expression matrix columns align exactly.
5. Platform feature identifiers map one-to-one to matrix identifiers.
6. Source and processed outputs receive SHA-256 fingerprints.
7. Clinical use and production promotion remain false.

Passing these checks only establishes data intake integrity. It does not establish model accuracy, clinical validity, multi-center independent validation, or TRL 5.

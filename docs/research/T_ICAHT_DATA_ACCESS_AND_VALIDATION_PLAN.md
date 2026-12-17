# T-ICAHT data access and validation plan

## Priority source

**Rejeski et al., Blood 2025 — T-ICAHT: grading and prognostic impact of
thrombocytopenia after CAR T-cell therapy**

Publication: https://pmc.ncbi.nlm.nih.gov/articles/PMC12783514/  
DOI: 10.1182/blood.2025028833  
Corresponding author: Roni Shouval, Memorial Sloan Kettering Cancer Center  
Public contact listed in article: shouvalr@mskcc.org  
Public implementation: https://github.com/Shouval-Lab/T-ICAHT-Grading

The paper describes a 744-patient, four-center adult development cohort plus
three separate external-validation cohorts totaling 599 patients:
- Sheba academic point-of-care NHL cohort: n=135.
- BCMA-directed multiple myeloma cohort: n=191.
- Adult and pediatric B-ALL cohort: n=273 (138 adults and 135 children).

The article states that supporting data are available on reasonable request
from the corresponding author, subject to institutional and ethical approvals.
CellForge has not contacted the author, received any dataset, or obtained
permission. A responsible institutional principal investigator must submit
the request and secure approvals; this plan is not evidence that access has
been granted.

## Requested de-identified fields

Request separate, pseudonymized files for the 744-patient development cohort
and each of the three external cohorts. Do not combine them.

1. Stable pseudonymous patient key, cohort role (development/external cohort),
   center/site code, disease subtype, CAR target and product.
2. Infusion-relative day and platelet value for every available measurement
   from baseline through at least day 100; original unit and normalized unit.
3. All same-day repeat platelet measurements, not only a selected minimum or
   maximum; lab date may be replaced by integer days relative to infusion.
4. Platelet transfusion dates (relative days), count, and any source variables
   needed to distinguish a transient post-transfusion rise from endogenous
   recovery.
5. Progression, subsequent anti-cancer therapy, death and last-follow-up
   censoring as relative-day indicators, with explicit event definitions.
6. Original early/late T-ICAHT grade labels, author-calculated daily series if
   available, and exact R-code version/commit, parameters, interpolation and
   gap-bridging implementation used for the paper.
7. CBC/ANC series, CRS/ICANS ASTCT grades and timing, infections, bleeding
   events, platelet/RBC transfusions and relevant hospitalization outcomes.
8. Disease/product, bridging therapy, baseline platelet count, HEMATOTOX
   components, performance status, LDH, prior lines and other prespecified
   covariates with a data dictionary.
9. Cohort inclusion/exclusion flow, reasons for missing longitudinal samples,
   repeated-measurement policy, site-level completeness, and a cross-study
   overlap key or a privacy-preserving de-duplication method.

Do not request names, full dates of birth, addresses, contact details, medical
record numbers, or any direct identifiers. All dates should be represented as
relative days or other non-identifying study time.

## Additional independent dataset candidate

**CHU Rennes, 2026 — Temporal dynamics of immune effector cell-associated
haematotoxicity: Linking early and late cytopenias after CAR T cells**

Publication: https://pmc.ncbi.nlm.nih.gov/articles/PMC13570221/

The published single-center cohort includes 169 adults and requires at least
two blood tests per month over at least 90 days. The paper focuses on ANC-based
early/late ICAHT and ASTCT CRS/ICANS. Its data statement says patient-level
data are available on request but not public for privacy/ethical reasons.
Request the full de-identified CBC time series and confirm that platelet
values, units, and infusion-relative days are present before considering it a
T-ICAHT dataset. Do not assume platelet data are included simply because the
article describes repeated blood tests.

## Frozen validation protocol after lawful receipt

1. Verify signed data-use/ethics approvals, source/version provenance,
   per-file SHA-256, patient uniqueness, repeated rows, units and time origin.
2. Reproduce author-reported grades on the 744-patient development cohort only
   using the exact author code/version. Do not tune against the 599-patient
   external cohorts.
3. Resolve the article Table 1 vs public R-code differences before scoring:
   early 0-30 vs 0-37, strict vs inclusive thresholds, recovery-gap handling,
   late qualifying-observation rule and the article footnote.
4. Freeze a grading specification and test it independently against the
   author's grade labels. Predefine tolerances and subgroup reporting.
5. Evaluate each external cohort separately (NHL, BCMA-MM, adult/pediatric
   B-ALL). Report exact-grade agreement, weighted kappa, absolute grade error,
   missingness/coverage, calibration only if a probability model is fitted,
   and subgroup differences with uncertainty intervals.
6. Keep the data and all derived research artifacts in the approved research
   environment. Do not place patient rows in dashboard API responses,
   screenshots, logs, CI artifacts or public GitHub commits.
7. Obtain an independent hematology/statistical reviewer sign-off. A passing
   software test is not a clinical validation or regulatory authorization.

## Current decision

`BLOCKED_PENDING_APPROVED_DATA_ACCESS_AND_RULE_ADJUDICATION`

No data request has been sent and no patient-level source file has been
received by CellForge. This protocol is a request checklist only.

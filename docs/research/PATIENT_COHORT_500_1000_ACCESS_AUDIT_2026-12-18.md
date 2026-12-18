# 500–1,000 patient acquisition and compatibility audit

**Review date:** 2026-12-18  
**Project:** CellForge / Barekat Advanced Cell Therapy Products  
**Parent branch:** `data/real-cohort-ingestion`  
**Scope:** Real-world patient-level CAR-T response cohorts, prioritizing pretreatment/baseline predictors and clinically defined outcomes.

## Executive decision

A 500–1,000 patient **clinical-outcome cohort may be achievable through controlled research-data requests**, but no newly identified cohort in this audit is a freely downloadable, patient-level file ready for Git ingestion.

The strongest near-term request combination is:

- **624 patients:** four-center international LBCL cohort (US and Israel), with clinical data recorded in REDCap; de-identified clinical data are available on request from the corresponding authors.
- **302 infused patients:** UK national second-line axi-cel cohort; de-identified clinical data are available on request from the corresponding author.

This gives a *potential* 926 records before access approval, overlap checks, completeness review and endpoint harmonization. It is not a current repository count and must not be reported as 926 acquired patients.

A second large candidate is the Japanese registry cohort of 913 patients. DESCAR-T has a newer 1,542-patient LBCL response-kinetics analysis, but its individual-level data are controlled by LYSARC and reuse requires governing/scientific committee approval. DESCAR-T publications with 925 and 809 patients are analyses of the same registry and must not be added as independent cohorts.

## Ranked candidate register

| Priority | Cohort | Published N | Population / scope | Data access evidence | Current acquisition status |
|---|---|---:|---|---|---|
| A1 | Deschênes-Simard et al., multicenter cohort | 624 infused | R/R LBCL; axi-cel 344, tisa-cel 142, liso-cel 138; four centers in US and Israel; clinical data in REDCap | De-identified clinical data available on reasonable request from corresponding authors | Request required; no patient-level file acquired |
| A2 | UK National CAR T Service, second-line axi-cel | 302 infused (345 approved) | LBCL, second-line axi-cel; national cohort | De-identified clinical data available on request; not publicly available for privacy/ethical reasons | Request required; no patient-level file acquired |
| B1 | Japanese nationwide registry | 913 | R/R LBCL; registry analysis comparing 2019–2021 and 2022–2024 | Patient-level data availability and request route not yet verified in this audit | Hold pending data-availability verification |
| B2 | DESCAR-T response-kinetics analysis | 1,542 | Adults with LBCL after at least two prior therapies; French nationwide registry | Controlled access by LYSARC; reuse subject to LYSA governing and scientific committee review; request directed to corresponding author | Controlled-access request required |
| B3 | DESCAR-T severe CRS/ICANS analysis | 925 | LBCL treated with axi-cel or tisa-cel; ASTCT-graded CRS and ICANS | Same DESCAR-T registry; access conditions apply | Do not count separately from other DESCAR-T analyses |
| B4 | DESCAR-T product comparison | 809 | R/R DLBCL; axi-cel and tisa-cel | Same DESCAR-T registry | Do not count separately from other DESCAR-T analyses |
| C1 | EBMT CAR-T registry organ-toxicity study | 492 | LBCL; axi-cel 315, tisa-cel 177 | Individual-level data access not established here | Access verification required; likely endpoint-limited |
| C2 | EU/US multicenter cohort | 374 | Axi-cel/tisa-cel; baseline features and survival | Patient-level access not established here | Overlap and access review required |
| C3 | Dutch CAR-T Tumorboard | 250 referred; 145 infused | R/R LBCL; axi-cel | Patient-level access not established here | Smaller; do not count referred and infused patients together |
| Exclude from row-level target | CIBMTR 927 | 927 | 87 US centers; ASTCT CRS/ICANS | Published report indicates aggregate reference only; individual patient-level data unavailable | Not eligible for patient-level training/validation |

## Evidence and source links

1. **624-patient four-center cohort** — “Comparative real-world outcomes of CD19-directed CAR T-cell therapies in large B-cell lymphoma,” Blood Advances (2025), PMID 40815804, PMCID PMC12615284. The study included 624 patients treated from April 2016 to July 2024 across MSKCC, Hackensack University Medical Center, Rambam Health Care Campus and Chaim Sheba Medical Center. Clinical records were entered in REDCap. Data statement: available upon reasonable request from corresponding authors Xavier Deschênes-Simard (xavier.deschenes-simard@umontreal.ca) and Michael Scordo (scordom@mskcc.org).  
   https://pmc.ncbi.nlm.nih.gov/articles/PMC12615284/

2. **UK 302 infused cohort** — “Outcomes of second-line axicabtagene ciloleucel for large B-cell lymphoma in the UK,” HemaSphere (2026), PMID 41743266, PMCID PMC12931166. Of 345 patients approved, 302 were infused. The data availability statement says de-identified clinical data can be made available on request from the corresponding author and are not public because of privacy/ethical restrictions.  
   https://pmc.ncbi.nlm.nih.gov/articles/PMC12931166/

3. **Japanese 913-patient registry** — “Drivers of temporal improvement in CAR T-cell therapy for large B-cell lymphoma: a Japanese nationwide registry analysis,” Blood Advances (2026), PMID 42018609, PMCID PMC13315725. The abstract reports 913 patients. Exact patient-level access terms must be checked before counting this as obtainable.  
   https://pmc.ncbi.nlm.nih.gov/articles/PMC13315725/

4. **DESCAR-T 1,542-patient response kinetics** — “Response kinetics following CAR T-cell therapy for large B-cell lymphoma: a LYSA study from the DESCAR-T registry,” Bone Marrow Transplantation (2026). Data are controlled by LYSARC; reuse for lymphoma research requires review and approval by the appropriate LYSA governing and scientific committees; requests should be directed to the corresponding author.  
   https://www.nature.com/articles/s41409-026-03001-0

5. **DESCAR-T 925-patient CRS/ICANS study** — “Novel prognostic scoring systems for severe CRS and ICANS after anti-CD19 CAR T cells in large B-cell lymphoma,” J Hematol Oncol (2024), PMID 39107847, PMCID PMC11305039.  
   https://pmc.ncbi.nlm.nih.gov/articles/PMC11305039/

6. **CIBMTR 927-patient aggregate reference** — recorded in the existing candidate registry as aggregate-only, with no individual patient-level data available. It must not be used as row-level training data.

## Critical compatibility boundary

The 624- and 302-patient cohorts are promising **clinical baseline/outcome** datasets. The publications describe demographics, disease/treatment characteristics, product, bridging therapy, response and survival/toxicity outcomes. They do not establish that the same patients have the molecular assay fields used by CellForge (for example, expression signatures, HLA alleles or antigen-expression measurements).

Therefore create two distinct evidence tracks:

### Track A — clinical baseline response model

Potential variables, subject to the actual data dictionary and request response:

- Age and sex
- Disease subtype, stage, disease burden and prior treatment lines
- Performance status and relevant baseline laboratory markers (for example LDH, CRP, ferritin, platelets), only where measured before infusion
- CAR-T product and treatment line
- Bridging therapy and response to bridging therapy
- Infusion date/time origin and pre-specified response endpoint
- Best overall response / complete response, PFS and OS, with censoring dates and follow-up definitions

Do not assume every cohort contains every variable. Obtain a codebook and missingness report before inclusion.

### Track B — molecular / multimodal response model

Requires the same patient to have a valid linkage between:
- Pretreatment molecular assay and specimen type
- Patient/sample identifier and assay timepoint
- CAR-T product and relevant treatment context
- Explicit response outcome and follow-up

The clinical cohorts above cannot be called molecularly compatible unless paired molecular data are supplied and the linkage is documented. Keep GSE325315 (91-patient plasma cfRNA) as a separate molecular research cohort until a compatible independent molecular cohort is found.

## Counting and inclusion rules

A record enters the eligible patient count only when all required conditions pass:

1. One unique, de-identified patient key within the source cohort.
2. Confirmed receipt of CAR-T infusion for the primary treated-patient analysis; referred/approved-but-not-infused records are tracked separately.
3. Disease and CAR-T product are known.
4. Predictor measurement occurs before the prediction time origin; post-infusion variables cannot leak into a pre-infusion model.
5. The response label definition, assessment window and follow-up/censoring are available.
6. Source provenance, data dictionary, license/DUA and ethics/IRB conditions are documented.
7. Duplicate/overlap checks are performed across publications and registries before summing cohort sizes.

DESCAR-T analyses (809, 925, 1,542 and related publications) are not independent samples merely because the paper Ns differ. Registry-level overlap must be reconciled. The same applies to national registry analyses and their subcohorts.

## Immediate acquisition actions

1. Send formal research-data requests for the 624-patient and UK 302-patient cohorts, requesting a de-identified patient-level extract, full codebook, endpoint definitions, missingness summary, data provenance, permitted-use terms and an overlap statement.
2. Ask the DESCAR-T corresponding author/LYSA process for the data-request application route, required scientific proposal, committee schedule, DUA and feasible extract variables.
3. Verify the Japanese 913-patient paper's exact data availability statement and request route before adding it to the acquisition target.
4. Ask each provider to confirm whether baseline molecular assay data are available and linkable at patient level; otherwise classify the cohort as clinical-only.
5. Do not download or commit controlled patient-level data into public GitHub. Store only approved de-identified research extracts in an access-controlled environment; keep source manifests, hashes and non-sensitive documentation in the repository.

## Current conclusion

- **Potential clinical cohort size:** 624 + 302 = 926 published infused patients across two distinct study programs, subject to access approval, eligibility and overlap verification.
- **Additional high-value option:** DESCAR-T 1,542, but controlled access and same-registry overlap rules apply.
- **Molecularly matched 500–1,000 patients:** not established. The current public evidence does not justify claiming this target is already available.
- **Repository status:** this audit is a research/access plan only. No controlled patient-level records were downloaded or added.
- **Use boundary:** research only; no clinical deployment, diagnosis, treatment selection or dosing.

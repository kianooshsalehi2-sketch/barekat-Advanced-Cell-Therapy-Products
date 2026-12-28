# P0-01 — Controlled Data Access Request Package

**Purpose:** prepare legitimate access requests for patient-level CAR-T research data that could support CellForge's next scientific model versions.  
**Status:** request packages prepared for review; no request has been sent and no access has been granted.  
**Data boundary:** no PHI or direct identifiers will be requested or stored in GitHub/CI.

---

## 1. Research request objective

CellForge is a research-software prototype for CAR-T response and cell-therapy workflow analysis. The immediate scientific objective is to evaluate whether real patient-level datasets can support one or more narrowly defined research models using measurements actually collected before or after infusion.

The current CellForge v2 response model expects eight tumor-antigen expression values, two HLA allele dosage values, a CAR category and response outcome. Public cohorts reviewed to date do not provide this entire schema as one coherent patient-level dataset. We will not infer calibrated surface-protein abundance from RNA-seq, infer HLA genotype from transcript abundance, or merge incompatible assay types.

The request therefore separates three research questions:

1. **Tumor antigen / response:** quantitative pre-treatment target-antigen measurements (initially CD19) and clinical response for an antigen-specific LBCL cohort.
2. **CAR product phenotype / outcome:** infusion-product cellular phenotype and longitudinal clinical outcomes for an anti-CD19 CAR-T cohort.
3. **Clinical outcomes / safety:** standardized response, PFS, CRS, ICANS and ICAHT endpoints for a multicentre cohort, with source definitions and timing preserved.

No requested dataset will be used for clinical decision support or treatment selection.

## 2. Request A — CD19 quantitative tumor measurement cohort

**Publication:** Corona et al., *Blood Cancer Discovery* (2026), DOI 10.1158/2643-3230.BCD-25-0501.

The study reports n=301 LBCL patients with quantitative pre-treatment CD19 assessment by flow cytometry, IHC and RNA-seq. Public supplements include sample-level CD19 alteration/copy-number tables and RNA-seq count matrices. Other supporting data are available from the corresponding author upon reasonable request and institutional approval.

**Requested minimum variables (pseudonymized):**

| Domain | Required fields |
|---|---|
| Linkage | random study-specific subject key; sample key; biopsy/sample timepoint |
| Treatment | actual CAR-T product name, target, infusion date relative to sample, bridging / lymphodepletion context |
| Antigen | quantitative flow cytometry CD19 value with units, assay platform, calibration/control method; IHC score and method; RNA-seq raw/normalized count source |
| Disease | LBCL subtype/histology, prior treatment lines and baseline disease burden where permitted |
| Outcomes | source-defined best response, response timepoint, duration of response, PFS time/event and follow-up/censoring |
| Quality | missingness, duplicate/repeat sample indicator, assay batch, site and measurement date offset |

**Pre-specified restrictions:**
- Keep flow cytometry, IHC and RNA-seq as separate modalities initially.
- Do not interpret transcript abundance as calibrated cell-surface protein density without a validation/calibration study.
- Preserve multiple samples per subject; group all repeated samples by subject during splitting.
- Do not combine different CAR targets/products as if their antigen biology were identical.
- The public RNA-seq/WES supplements are an initial audit source; the request for additional quantitative flow/IHC patient-level values must be approved by the source institution.

**Public contact/source:** corresponding-author contact in the article/PDF; request must be made through an eligible institutional research channel and subject to approval. No message is sent by this repository workflow.

## 3. Request B — Multicentre product phenotype / outcomes cohort

**Publication:** Budka et al., *Nature Medicine* (2026), DOI 10.1038/s41591-026-04707-w.

The study describes a discovery meta-cohort of 580 axi-cel-treated patients and an independent 203-patient validation cohort. It includes flow-cytometry-derived infusion-product phenotypes and clinical outcomes.

The publication's data-availability terms state that anonymized IPD may be requested by qualified external researchers, with a CV, non-conflict declaration, and a proposal that includes a statistician. Data access is discretionary and dependent on proposal merit, availability and intended use. The published contact is medinfo@kitepharma.com.

**Request package should include:**
1. Principal investigator and institutional affiliation.
2. Researcher CV(s) and non-conflict declaration.
3. Named statistician and statistical analysis plan.
4. Defined population: LBCL anti-CD19 CAR-T, preserving axi-cel and brexu-cel strata separately.
5. Pre-specified outcomes: best response, duration of response, PFS, overall survival and separately defined CRS/ICANS safety endpoints, if those variables are available and permitted.
6. Product phenotype fields: source flow-cytometry panel, naive-like T-cell subsets, memory/exhaustion markers and measurement units.
7. Data minimization, pseudonymization, retention, access controls and deletion plan.
8. Explicit statement that the data will support research only and will not be used for patient-level treatment decisions.

**Important:** this cohort is highly relevant to a separate CAR-product phenotype model; it does not automatically supply the complete tumor-antigen/HLA input contract of v2.

## 4. Request C — EBMT multicentre registry research proposal

**Registry route:** EBMT CAR-T Registry / relevant Working Party / GoCART Coalition.

EBMT explains that a CAR-T research proposal may be submitted to a relevant Working Party or GoCART. If accepted, researchers may gain access to data from their centre and, depending on scope and approvals, other centres or registry-wide records. Dedicated EBMT statisticians, data managers and study coordinators may support selected proposals.

**Proposed initial title:**  
*Retrospective multicentre analysis of pre-infusion CAR-T product and tumour characteristics associated with response and early toxicity in LBCL.*

**Proposed eligibility and scope:**
- Adults treated with commercial anti-CD19 CAR-T for LBCL, subject to available registry definitions and consent.
- Distinguish axi-cel, tisa-cel, liso-cel and other products; never pool without a prespecified product-stratified analysis.
- Preserve line of therapy, bridging therapy, lymphodepletion, baseline disease burden and centre.
- Preserve response assessment definitions and timing.
- Extract CRS, ICANS and ICAHT only where the registry records a sufficiently harmonized grading definition, onset timing, duration and follow-up.
- Treat patient-level target antigen or HLA assays as absent unless the registry/source actually contains them; these fields must not be inferred.

**Required governance before any patient-level use:**
- Working Party / GoCART proposal acceptance.
- Confirmation of applicable registry rules and participating-centre conditions.
- Applicable informed consent and data-protection review.
- Local ethics committee / Data Protection Officer review where required.
- Data-use agreement and approved secure environment.
- A prespecified statistical analysis plan and source-variable dictionary.

**Access status:** no EBMT access or institutional collaboration has been granted by CellForge at this stage. Registry data are not an open-download public dataset.

## 5. Requested data dictionary for any partner centre

Before accepting a partner dataset, request a data dictionary containing:

- pseudonymous patient and sample keys (no names, dates of birth, addresses or hospital record numbers);
- source centre and assay platform;
- specimen type and exact collection time relative to leukapheresis, lymphodepletion and infusion;
- CAR target, commercial product, construct/generation if known, and manufacturing attributes if permitted;
- antigen measurement type, units, assay calibration and quality-control flags;
- HLA allele resolution, typing method, genotype/dosage semantics and missingness;
- response definition and assessment timepoint;
- PFS / OS time and event indicators with censoring rules;
- CRS grading scale/version, maximum grade, onset and duration;
- ICANS grading scale/version, maximum grade, onset and duration;
- ICAHT definition, blood-count thresholds, persistence and time window;
- prior therapy, bridging therapy, lymphodepletion, disease burden and major confounders;
- consent, ethics, data-use, retention, deletion and redistribution terms.

## 6. CellForge intake and acceptance gate

A received dataset is not automatically accepted. It must pass:

1. Source authenticity and permission verification.
2. Study and centre provenance recording.
3. Patient/sample identity and repeated-measure reconciliation within the source's pseudonymized key space.
4. Assay platform, unit, timepoint, product and endpoint mapping.
5. Feature compatibility audit against the intended model version.
6. Missingness, outlier, class-balance and label-quality review.
7. Patient-grouped split and independent holdout protection.
8. SHA-256 fingerprints, source URLs, retrieval date and reproducible transformation log.
9. Explicit confirmation that no direct identifiers or unauthorized PHI enter GitHub or CI.
10. A documented rejection reason where the schema, endpoint or permissions are insufficient.

## 7. Current request status

| Route | Request package | Submitted | Access granted |
|---|---|---|---|
| CD19 quantitative study | Prepared in this document | No | No |
| Kite 580/203 product phenotype IPD | Requirements and variables prepared | No | No |
| EBMT registry / Working Party | Proposal scope and data dictionary prepared | No | No |

External submissions require a legitimate institutional applicant, eligible researcher, statistician, relevant ethics/privacy process and, where applicable, a qualified clinical partner. These prerequisites cannot be generated by modifying CellForge code. Until a real submission and approval occur, these routes remain external dependencies.

---

## Sources

- Corona et al. (2026), DOI 10.1158/2643-3230.BCD-25-0501: https://pubmed.ncbi.nlm.nih.gov/42671910/
- Budka et al. (2026), DOI 10.1038/s41591-026-04707-w: https://www.nature.com/articles/s41591-026-04707-w
- EBMT CAR-T Data Collection Initiative: https://www.ebmt.org/registry/ebmt-car-t-data-collection-initiative
- EBMT research-proposal and consent FAQs: https://www.ebmt.org/registry/ebmt-car-t-data-collection-initiative-faqs

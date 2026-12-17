# Draft: T-ICAHT source-data request

**Recipient:** Roni Shouval, corresponding author  
**Public contact listed in the article:** shouvalr@mskcc.org  
**Publication:** Rejeski et al., *T-ICAHT: grading and prognostic impact of thrombocytopenia after CAR T-cell therapy*, Blood (2025)  
**DOI:** 10.1182/blood.2025028833  
**Status:** Draft only. Not sent. Must be reviewed and submitted by an authorized institutional principal investigator.

---

**Subject:** Request for de-identified T-ICAHT longitudinal platelet data and source grading specification

Dear Dr. Shouval,

I am writing on behalf of **[institution / research group]**, led by **[principal investigator and institutional title]**. We are preparing a research-only, non-clinical software validation study concerning the reproducibility and transportability of T-ICAHT grading after CAR T-cell therapy.

We read your Blood 2025 paper, *T-ICAHT: grading and prognostic impact of thrombocytopenia after CAR T-cell therapy*, with interest. The article reports a four-center development cohort of 744 patients and three separate validation cohorts totaling 599 patients. We would like to ask whether access to the de-identified data and exact grading specification may be considered under your institution's data-sharing, ethics, and data-use requirements.

To reproduce the published grading specification before evaluating external transportability, we would request the following, if available and permissible:

1. **Separate cohort files and role labels:** the 744-patient development cohort and each external-validation cohort separately (Sheba NHL, BCMA multiple myeloma, and adult/pediatric B-ALL). We will preserve cohort roles and will not pool development and external-validation data.
2. **Longitudinal platelets:** all available platelet measurements from baseline through at least day 100, with pseudonymous subject key, infusion-relative integer day, platelet value, original unit, and unit conversion specification.
3. **Repeated and support events:** all same-day repeated measurements, platelet transfusions and other relevant platelet-support interventions, with infusion-relative days.
4. **Censoring and clinical context:** progression, subsequent anti-cancer therapy, death and last follow-up as relative-day variables, including event definitions and rules for censoring observations.
5. **Reference grading:** author-calculated daily platelet series (if retained), early and late T-ICAHT grades, grade adjudication notes and any reference labels used for the published analyses.
6. **Exact computational specification:** the R script/notebook version or commit used for the final paper, parameters, interpolation and gap-handling rules, treatment of non-transient recovery, late-window observation criteria, and any differences between the manuscript table/footnote and public repository code.
7. **Data dictionary and cohort descriptors:** center, disease subtype, CAR target/product, relevant baseline variables and follow-up definitions, along with missingness and exclusion summaries. We would not require direct identifiers or full calendar dates.

Our intended validation would be performed in an appropriately approved research environment. The development cohort would be used only for source concordance and implementation verification. The three external cohorts would remain locked and would be evaluated separately, without model or threshold retuning. We would not use these data for treatment recommendations or clinical decisions, and would not place patient-level records in public repositories, application logs, dashboards, CI artifacts or screenshots.

Before any transfer, we would be pleased to follow the appropriate IRB/ethics review, data-use agreement, institutional approvals, security review and any other requirements you specify. We would also welcome guidance on whether there is an established repository or data-access process that we should use instead.

Thank you for considering the request and for your work on this grading framework.

Kind regards,

**[Principal investigator name]**  
**[Academic / hospital affiliation]**  
**[Institutional email]**  
**[Research group / department]**  
**[Institutional ethics approval or submission reference, if available]**

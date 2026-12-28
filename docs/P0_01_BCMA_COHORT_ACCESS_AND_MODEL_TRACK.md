# BCMA target-specific clinical cohort candidate — intake and access status

**Assessment date:** 2026-12-17  
**Study:** Rana et al., *Blood Cancer Journal* 16, 79 (2026)  
**DOI:** 10.1038/s41408-026-01474-2  
**Source:** https://www.nature.com/articles/s41408-026-01474-2

## Why this cohort matters

This is a clinically relevant, single-center real-world dataset for a separate BCMA antigen-density research track in relapsed/refractory multiple myeloma (RRMM). The study reports 76 patients with BCMA measurements at baseline and/or relapse. Baseline measurements were available in 70 patients; 26 had relapse measurements; 20 had both timepoints. Median follow-up was 16.4 months.

At baseline, BCMA was measured by:
- flow cytometry alone in 43 patients;
- IHC alone in 13 patients;
- both methods in 14 patients.

The flow-cytometry measurement is normalized MFI, calculated as abnormal plasma-cell BCMA MFI minus background lymphocyte MFI. The reported baseline median normalized MFI was 1,512 (range 40–9,299). IHC uses a separate H-score (median 200; range 10–300). The two methods should remain distinct: the paper reports very poor baseline agreement between flow and IHC (Spearman 0.007; Cohen's kappa 0.0).

Higher baseline BCMA by flow was associated with higher likelihood of VGPR/CR (p=0.007) and longer time to progression (p=0.005). Baseline expression was not significantly associated with CRS or ICANS in this cohort. These are associations reported by the source publication, not evidence that a CellForge model has been trained or validated.

## Clinical and assay scope

The cohort is single-center (Stanford University), includes standard-of-care cilta-cel and ide-cel, and uses pre-infusion bone-marrow plasma-cell measurements. Responses were assessed under IMWG criteria. TTP and OS were recorded; CRS and ICANS were defined under ASTCT criteria.

Do not mix:
- normalized MFI with percent-positive values or molecules/cell;
- IHC H-score with flow-cytometry values;
- baseline measurements with relapse measurements;
- RRMM/BCMA data with LBCL/CD19 cohorts.

Relapse samples should be a separate longitudinal analysis. The source also notes limitations including assay modality availability changing over time and the lack of genomic data to evaluate TNFRSF17 mutation/deletion.

## Access route

The article's data availability statement says data are available upon reasonable request to the corresponding author:

**Surbhi Sidana** — `surbhi.sidana@stanford.edu`

No request has been submitted, no data have been acquired, and no permission is recorded in CellForge. Any eventual request must be made through a qualified researcher/institution under the applicable ethics, consent, data-protection and data-use terms.

## CellForge decision

This source is a candidate for a **separate BCMA-specific RRMM research model**. It is not compatible with current CellForge v2 because it supplies only BCMA measurements and no complete eight-antigen/HLA/product schema. It is also single-center and cannot alone serve as an independent multicenter external validation cohort.

The machine-readable record is in `data/real/model_feature_contracts.json` under `bcma_surface_flow_rrmm_candidate`.

**Current gate:** source screened; request route documented; raw patient-level data and crosswalk not acquired; no model fit; no independent validation performed; no clinical-use claim.

# Dataset lifecycle inventory — 18 December 2026

## Scope and interpretation

This register covers **33 candidate sources** currently recorded for CellForge. It tracks four independent stages: identification, download, processing and quality review. A source may be identified without being downloaded, and a downloaded file may still be quarantined or unsuitable for model validation.

The evidence-based repository snapshot used for file-path checks is commit `497a75224e4b33ba3b910e411a55c66ee3e8e954` on branch `data/real-cohort-ingestion`; the lifecycle registry update is committed separately. A file is counted as persisted only when its path exists in that Git tree. GitHub Actions artifacts, interactive portals, publication supplements not yet extracted, and user-supplied links are **not** counted as repository files.

**Clinical-use guard:** every source is research-only. This inventory does not approve diagnosis, risk alerts, treatment selection or dosing.

## Status totals

### Download stage
- `access_required_not_acquired`: 7
- `aggregate_only_no_patient_level_data`: 1
- `blocked_source_reconciliation`: 1
- `ci_artifact_only_not_persisted`: 2
- `complete_in_repository`: 5
- `derived_research_export_in_repository`: 1
- `derived_table_in_repository`: 1
- `linked_geo_subset_not_downloaded`: 1
- `metadata_only_in_repository`: 3
- `not_applicable_patient_level`: 1
- `not_downloaded_public_source`: 5
- `portal_only_bulk_download_pending`: 1
- `public_download_not_started`: 1
- `public_processed_data_not_downloaded`: 1
- `publication_only_not_acquired`: 1
- `user_supplied_link_unverified`: 1

### Processing stage
- `baseline_crosswalk_processed_in_ci_artifact`: 1
- `biosample_metadata_audit_complete`: 1
- `descriptive_assay_qc_complete`: 1
- `exploratory_summary_processed_in_ci_artifact`: 1
- `expression_qc_complete_pairing_review_open`: 2
- `internal_lopo_baseline_evaluated`: 1
- `metadata_and_sample_mapping_parsed`: 1
- `metadata_parsed`: 1
- `not_applicable_patient_level`: 2
- `not_started`: 18
- `patient_manifest_and_research_baseline_complete`: 1
- `quarantined_label_semantics_unresolved`: 1
- `quarantined_source_count_mismatch`: 1
- `sample_metadata_and_expression_qc_complete`: 1

### Quality stage
- `blocked`: 2
- `blocked_for_t_icaht`: 1
- `blocked_patient_crosswalk`: 1
- `mechanistic_discovery_only`: 1
- `mechanistic_only`: 6
- `not_applicable_for_patient_level_model`: 1
- `not_assessed`: 9
- `orthogonal_dna_only`: 1
- `partial_access_and_endpoint_pending`: 1
- `partial_clinical_data_request_pending`: 1
- `partial_cross_study_harmonisation_pending`: 1
- `partial_disease_and_assay_shift`: 1
- `partial_internal_research_only`: 1
- `partial_orthogonal_tumor_reference_only`: 1
- `partial_post_infusion_non_independent`: 1
- `partial_research_only`: 1
- `partial_review_required`: 2
- `partial_weak_same_institution_holdout`: 1

## Dataset-by-dataset register

| Source | Research role | Download stage | Processing stage | Quality stage |
|---|---|---|---|---|
| `GSE153437` | independent_external_tumor_signature_validation_candidate | `complete_in_repository` (4 files) | `expression_qc_complete_pairing_review_open` | `partial_review_required` |
| `GSE153438` | independent_external_tumor_signature_validation_candidate | `complete_in_repository` (3 files) | `expression_qc_complete_pairing_review_open` | `partial_review_required` |
| `GSE197268` | orthogonal_pbmc_feature_compatibility_candidate_not_validated | `derived_table_in_repository` (1 files) | `quarantined_label_semantics_unresolved` | `blocked` |
| `GSE200296` | crs_mechanistic_cohort | `complete_in_repository` (52 files) | `descriptive_assay_qc_complete` | `partial_research_only` |
| `GSE216005` | icaht_mechanistic_cohort | `metadata_only_in_repository` (4 files) | `metadata_parsed` | `partial_access_and_endpoint_pending` |
| `GSE248835` | external_tumor_TME_signature_validation_candidate | `complete_in_repository` (4 files) | `sample_metadata_and_expression_qc_complete` | `partial_orthogonal_tumor_reference_only` |
| `GSE267097` | primary_real_response_baseline | `derived_research_export_in_repository` (5 files) | `internal_lopo_baseline_evaluated` | `partial_internal_research_only` |
| `GSE269379` | icans_mechanistic_cohort | `metadata_only_in_repository` (8 files) | `metadata_and_sample_mapping_parsed` | `mechanistic_only` |
| `GSE273170` | independent_PBMC_response_research_candidate | `blocked_source_reconciliation` (0 files) | `quarantined_source_count_mismatch` | `blocked` |
| `GSE283351` | small_car_t_product_exploratory_cohort | `not_downloaded_public_source` (0 files) | `not_started` | `mechanistic_only` |
| `GSE290722` | independent_PBMC_response_signature_transfer_candidate | `ci_artifact_only_not_persisted` (0 files) | `baseline_crosswalk_processed_in_ci_artifact` | `partial_cross_study_harmonisation_pending` |
| `GSE307356` | crs_icans_mechanistic_support | `not_applicable_patient_level` (0 files) | `not_applicable_patient_level` | `mechanistic_only` |
| `GSE325315` | priority_response_cohort | `complete_in_repository` (13 files) | `patient_manifest_and_research_baseline_complete` | `partial_weak_same_institution_holdout` |
| `Haematologica-2026-miRNA-53` | independent_center_orthogonal_plasma_miRNA_candidate | `metadata_only_in_repository` (2 files) | `biosample_metadata_audit_complete` | `blocked_patient_crosswalk` |
| `JCI207142-WRS` | early_post_infusion_toxicity_monitoring_candidate | `ci_artifact_only_not_persisted` (0 files) | `exploratory_summary_processed_in_ci_artifact` | `partial_post_infusion_non_independent` |
| `GSE241783` | independent_infusion_product_response_and_icans_research_candidate | `not_downloaded_public_source` (0 files) | `not_started` | `not_assessed` |
| `CIBMTR-927-CD19-CRS-ICANS-2026` | multicenter_external_clinical_endpoint_reference_for_CRS_ICANS | `aggregate_only_no_patient_level_data` (0 files) | `not_applicable_patient_level` | `not_applicable_for_patient_level_model` |
| `BCMA-ICAHT-245-2026` | independent_multicenter_ICAHT_clinical_endpoint_research_candidate | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `ImmunoCAR-Atlas-43-Studies-2026` | multi_study_single_cell_response_signature_discovery_and_transfer | `portal_only_bulk_download_pending` (0 files) | `not_started` | `mechanistic_discovery_only` |
| `GSE307358` | mechanistic_paired_pbmc_rnaseq_context_only | `not_downloaded_public_source` (0 files) | `not_started` | `mechanistic_only` |
| `DEBOER_NETHERLANDS_245_CD19_ICAHT_2025` | independent_external_CD19_LBCL_hematotoxicity_validation_candidate | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `CELL_THERAPY_CONSORTIUM_LATE_CYTOPENIA_444_2026` | independent_external_late_neutropenic_icaht_cohort_candidate | `publication_only_not_acquired` (0 files) | `not_started` | `blocked_for_t_icaht` |
| `IRAJIZAD_PREINFUSION_PROTEOMICS_CRS_ICANS_98_2026` | independent_external_preinfusion_proteomics_toxicity_candidate | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `REJESKI_T_ICAHT_744_AND_599_2025` | priority_source_concordance_and_external_T_ICAHT_validation_candidate | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `CHU_RENNES_ICAHT_169_2026` | single_center_external_longitudinal_ICAHT_CRS_ICANS_candidate | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `RADE_BCMA_SINGLE_CELL_ATLAS_61_2026` | open_mechanistic_longitudinal_single_cell_BCMA_response_toxicity_candidate | `public_download_not_started` (0 files) | `not_started` | `mechanistic_only` |
| `MAURA_BCMA_IDENTITY_ESCAPE_102_2026` | controlled_access_mechanistic_BCMA_resistance_multiomics_candidate | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `HOSOYA_BCMA_CTDNA_CAR_CFDNA_64_2025` | orthogonal_liquid_biopsy_DNA_response_monitoring_candidate | `public_processed_data_not_downloaded` (0 files) | `not_started` | `orthogonal_dna_only` |
| `ATANACKOVIC_BCMA_CAR_T_BIOMONITORING_39_2025` | post_infusion_BCMA_CAR_T_cell_response_and_toxicity_mechanistic_candidate | `linked_geo_subset_not_downloaded` (0 files) | `not_started` | `partial_clinical_data_request_pending` |
| `GSE290061` | small_n_longitudinal_BCMA_CAR_T_single_cell_mechanistic_dataset | `not_downloaded_public_source` (0 files) | `not_started` | `mechanistic_only` |
| `EGA_CD19_CAR_T_INFUSION_PRODUCT_59_LBCL` | controlled_access_CD19_LBCL_CAR_T_product_single_cell_transcriptomics | `access_required_not_acquired` (0 files) | `not_started` | `not_assessed` |
| `GSE153670` | independent_tumor_transcriptome_response_validation_candidate | `not_downloaded_public_source` (0 files) | `not_started` | `partial_disease_and_assay_shift` |
| `ZENODO-22903018` | open_car_t_single_cell_discovery_candidate | `user_supplied_link_unverified` (0 files) | `not_started` | `not_assessed` |

## Important limitations and follow-up

1. **Direct cfRNA response validation remains blocked.** GSE325315 is a 91-participant single-institution study with a locked 35-participant same-institution holdout; its CellForge research result is weak/non-promotable (AUC 0.616, 95% CI 0.404–0.808, specificity 0.20). It is not multicenter external validation.
2. **Do not pool different assay modalities.** Plasma mRNA cfRNA, plasma miRNA, tumor RNA-seq, tumor NanoString, PBMC scRNA-seq, CAR-product assays, ctDNA/CAR-cfDNA, proteomics and in-vitro perturbation studies have different feature contracts and use boundaries.
3. **Moffitt pair handling is not resolved for neurotoxicity.** GSE153437 and GSE153438 share 15 specimen-level EXP tokens within one study; one neurotoxicity label pair is discordant. These are paired assay subseries, not independent cohorts.
4. **Haradhvala/GSE197268 remains quarantined.** Its 20-row derived table cannot be scored until the source three-class outcome semantics, patient mapping and product coding are resolved.
5. **CI artifact is not durable repository storage.** GSE290722 and JCI207142-WRS are recorded as CI-artifact-only for the relevant processed materials; no patient-level source rows are represented as committed repository data.
6. **Access-controlled cohorts remain requests, not acquisitions.** This includes Rejeski T-ICAHT, CHU Rennes, BCMA cohorts, EGA, Maura and the preprint proteomics cohort. No access is presumed.
7. **Zenodo record 22903018 is not yet verified.** It is recorded from the user-supplied URL only. Its title, license, contents, authorship, sample identifiers and relationship to other CAR-T atlases must be checked before download or cohort counting.
8. **ImmunoCAR Atlas is a discovery portal, not an ingested patient-level dataset.** The current repository snapshot contains no bulk h5ad or archived patient-level metadata from that portal.

## Next operational order

1. Verify and archive metadata for Zenodo 22903018 and ImmunoCAR Atlas, without downloading multi-gigabyte matrices by default.
2. Persist CI-only metadata/expression artifacts to an approved research storage location with source URL, byte size and SHA-256, or explicitly leave them artifact-only with expiry recorded.
3. Resolve the Moffitt EXP964RNA13 neurotoxicity discrepancy and document the specimen-to-patient identity limits.
4. Complete source-level patient/sample, timepoint, product and outcome reconciliation for each candidate before analysis.
5. Request controlled-access data only through an authorized institutional PI and approved DUA/ethics workflow.
6. Keep the clinical-use flag false and preserve assay-specific validation tracks.

## Status vocabulary

- `complete_in_repository`: core public source matrix/raw files and supporting metadata are tracked in Git.
- `derived_*_in_repository`: only a derived research table/export is tracked; not the complete source cohort.
- `metadata_only_in_repository`: sample/source metadata are tracked but the relevant expression matrix/raw data are not.
- `ci_artifact_only_not_persisted`: evidence exists in a GitHub Actions artifact, not as tracked repository data.
- `access_required_not_acquired`: source requires controlled/author/institutional access; no file received.
- Other download statuses describe a source discrepancy, aggregate-only publication, portal-only access, non-public source or not-yet-started public download.
- Quality statuses always include the current boundary or blockers; no status here means clinical validation.

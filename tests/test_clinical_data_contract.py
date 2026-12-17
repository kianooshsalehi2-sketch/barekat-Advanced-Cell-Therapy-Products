"""Strict target-specific clinical data contract tests; fixtures are schema-only."""
import pandas as pd
import pytest

from barekat_cell_therapy.ml.clinical_data_contract import (
    validate_cd19_surface_expression_cohort,
    validate_independent_cd19_cohorts,
)


def _cohort(study: str, center: str, prefix: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Patient_ID": [f"{prefix}-001", f"{prefix}-002"],
            "Sample_ID": [f"{prefix}-S001", f"{prefix}-S002"],
            "Study_ID": [study, study],
            "Center_ID": [center, center],
            "Disease_Indication": ["LBCL", "LBCL"],
            "Specimen_Type": ["tumor_biopsy", "tumor_biopsy"],
            "Collection_Timepoint": ["pre_lymphodepletion", "pre_lymphodepletion"],
            "Days_From_Infusion": [-14, -10],
            "CAR_Target": ["CD19", "CD19"],
            "CAR_Product": ["axi-cel", "axi-cel"],
            "CD19_Surface_Expression_Value": [72.0, 28.0],
            "CD19_Assay_Method": ["flow_cytometry", "flow_cytometry"],
            "CD19_Assay_Units": [
                "percent_positive_tumor_cells",
                "percent_positive_tumor_cells",
            ],
            "CD19_Assay_Protocol": ["FACSLyric_panel_v1", "FACSLyric_panel_v1"],
            "Response_Definition": ["Lugano_ORR_day_90", "Lugano_ORR_day_90"],
            "Response_Assessment_Day": [90, 90],
            "Treatment_Response": [1, 0],
        }
    )


def test_cd19_flow_cohort_passes_schema_gate_only():
    result = validate_cd19_surface_expression_cohort(_cohort("STUDY-A", "CENTER-A", "DEV"))
    assert result["schema_compatible"] is True
    assert result["unique_patients"] == 2
    assert result["clinical_validity_established"] is False
    assert result["clinical_use_allowed"] is False


def test_rna_or_ihc_cannot_be_substituted_for_surface_flow_values():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame["CD19_Assay_Method"] = "rna_seq"
    with pytest.raises(ValueError, match="Only flow_cytometry"):
        validate_cd19_surface_expression_cohort(frame)


def test_post_infusion_antigen_measurement_is_rejected():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame.loc[0, "Days_From_Infusion"] = 7
    with pytest.raises(ValueError, match="before CAR-T infusion"):
        validate_cd19_surface_expression_cohort(frame)


def test_generic_car_simulator_labels_are_not_clinical_product_identifiers():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame["CAR_Product"] = "CARv2"
    with pytest.raises(ValueError, match="actual clinical product"):
        validate_cd19_surface_expression_cohort(frame)


def test_independent_external_cohorts_pass_structure_gate():
    development = _cohort("STUDY-A", "CENTER-A", "DEV")
    external = _cohort("STUDY-B", "CENTER-B", "EXT")
    result = validate_independent_cd19_cohorts(development, external)
    assert result["structural_compatibility_passed"] is True
    assert result["eligible_for_independent_validation"] is False
    assert result["patient_identifier_overlap"] == 0
    assert result["cross_study_identity_crosswalk_required"] is True
    assert result["cross_study_identity_independence_verified"] is False
    assert result["study_overlap"] is False
    assert result["center_overlap"] is False
    assert result["validation_metrics_calculated"] is False


def test_same_patient_across_cohorts_is_rejected():
    development = _cohort("STUDY-A", "CENTER-A", "DEV")
    external = _cohort("STUDY-B", "CENTER-B", "DEV")
    with pytest.raises(ValueError, match="Patient leakage"):
        validate_independent_cd19_cohorts(development, external)


def test_same_study_or_center_does_not_count_as_independent_external_validation():
    development = _cohort("STUDY-A", "CENTER-A", "DEV")
    external = _cohort("STUDY-A", "CENTER-B", "EXT")
    with pytest.raises(ValueError, match="different source study"):
        validate_independent_cd19_cohorts(development, external)


def test_missing_quantitative_cd19_is_rejected_not_imputed():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV").drop(
        columns=["CD19_Surface_Expression_Value"]
    )
    with pytest.raises(ValueError, match="missing required columns"):
        validate_cd19_surface_expression_cohort(frame)


def test_source_defined_flow_units_are_preserved_and_consistent():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame["CD19_Assay_Units"] = "molecules_per_cell"
    result = validate_cd19_surface_expression_cohort(frame)
    assert result["assay_units"] == "molecules_per_cell"

    frame.loc[1, "CD19_Assay_Units"] = "percent_positive_tumor_cells"
    with pytest.raises(ValueError, match="one explicit source-defined"):
        validate_cd19_surface_expression_cohort(frame)


def test_external_cohort_with_different_flow_units_is_rejected():
    development = _cohort("STUDY-A", "CENTER-A", "DEV")
    external = _cohort("STUDY-B", "CENTER-B", "EXT")
    external["CD19_Assay_Units"] = "molecules_per_cell"
    with pytest.raises(ValueError, match="assay_units"):
        validate_independent_cd19_cohorts(development, external)


def test_source_defined_nonpercentage_flow_scales_are_not_clamped_to_percent():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame["CD19_Assay_Units"] = "normalized_MFI"
    frame["CD19_Surface_Expression_Value"] = [1512.0, 9299.0]
    result = validate_cd19_surface_expression_cohort(frame)
    assert result["assay_units"] == "normalized_MFI"

    frame["CD19_Assay_Units"] = "molecules_per_cell"
    frame["CD19_Surface_Expression_Value"] = [15000.0, 24000.0]
    result = validate_cd19_surface_expression_cohort(frame)
    assert result["assay_units"] == "molecules_per_cell"


def test_percent_positive_values_still_enforce_the_percent_range():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame["CD19_Surface_Expression_Value"] = [101.0, 20.0]
    with pytest.raises(ValueError, match="within 0-100"):
        validate_cd19_surface_expression_cohort(frame)


def test_different_assay_protocols_within_cohort_are_rejected():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame.loc[1, "CD19_Assay_Protocol"] = "different_panel_or_gating"
    with pytest.raises(ValueError, match="one documented flow-cytometry assay protocol"):
        validate_cd19_surface_expression_cohort(frame)


def test_mixed_preinfusion_timepoints_within_cohort_are_rejected():
    frame = _cohort("STUDY-A", "CENTER-A", "DEV")
    frame.loc[1, "Collection_Timepoint"] = "pre_infusion"
    with pytest.raises(ValueError, match="one pre-treatment collection timepoint"):
        validate_cd19_surface_expression_cohort(frame)

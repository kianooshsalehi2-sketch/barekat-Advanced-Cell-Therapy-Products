"""Regression gates preventing PBMC research features from being misused as v2 inputs."""
import pandas as pd
import pytest

from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TUMOR_ANTIGENS
from barekat_cell_therapy.ml.data_audit import MODEL_FEATURE_COLUMNS, audit_response_training_frame


# Feature families confirmed by the author-derived cohort processing/harmonization code.
PBMC_RESEARCH_FEATURE_FAMILY = {
    "CD4_CM", "CD4_EM", "CD4_Naive", "Cycling_Tcells",
    "NK_dim", "NK_bright", "CD14_Mono", "Inter_Mono", "CD16_Mono",
    "pDCs", "B_lymphocytes", "CD16_to_CD14_ratio",
    "CD16_to_int_ratio", "Nkcells", "TNF_via_NFKB_CD16_Mono",
    "Myeloid", "Tcell", "Bcell",
}


def test_real_pbmc_feature_family_is_not_compatible_with_v2_feature_schema():
    assert set(MODEL_FEATURE_COLUMNS).isdisjoint(PBMC_RESEARCH_FEATURE_FAMILY)
    assert all(f"{antigen}_Expression" in MODEL_FEATURE_COLUMNS
               for antigen in TUMOR_ANTIGENS)
    assert {"car_efficacy", "HLA_A0201", "HLA_DRB10101"}.issubset(
        set(MODEL_FEATURE_COLUMNS)
    )


def test_pbmc_real_cohort_frame_fails_closed_for_v2_training():
    frame = pd.DataFrame({
        "Patient_ID": ["PBMC-A", "PBMC-B"],
        "response_1m_or_3m": ["R", "NR"],
        "CD16_Mono": [0.2, 0.1],
        "CD14_Mono": [0.3, 0.4],
        "TNF_via_NFKB_CD16_Mono": [1.2, -0.5],
    })
    with pytest.raises(ValueError, match="missing required pre-treatment columns"):
        audit_response_training_frame(frame)


def test_real_data_labels_are_not_silently_cast_into_v2_target():
    frame = pd.DataFrame({
        "Patient_ID": ["PBMC-A", "PBMC-B"],
        "CAR_Type": list(CAR_EFFICIENCY)[:2],
        "Treatment_Response": ["R", "NR"],
        **{f"{antigen}_Expression": [25.0, 60.0] for antigen in TUMOR_ANTIGENS},
        "HLA_A_0201": [1, 0],
        "HLA_DRB1_0101": [0, 1],
    })
    with pytest.raises(ValueError, match="binary labels"):
        audit_response_training_frame(frame)


def test_gse325315_cfrna_expression_cannot_be_renamed_into_v2_antigen_or_hla_inputs():
    """cfRNA gene counts are a separate feature family; never coerce them into v2."""
    frame = pd.DataFrame({
        "Patient_ID": ["CF-001", "CF-002"],
        "CAR_Type": ["CARv2", "CARv2"],
        "Treatment_Response": [1, 0],
        "ENSG00000004059.14": [125.0, 98.0],  # example gene-count feature, not CD19 surface density
        "ENSG00000196735.13": [72.0, 101.0],  # another transcript-count feature, not HLA genotype
    })
    with pytest.raises(ValueError, match="missing required pre-treatment columns"):
        audit_response_training_frame(frame)


def test_single_cd19_transcript_value_does_not_satisfy_eight_antigen_surface_panel():
    frame = pd.DataFrame({
        "Patient_ID": ["CD19-001", "CD19-002"],
        "CAR_Type": ["CARv1", "CARv1"],
        "Treatment_Response": [1, 0],
        "CD19_Expression": [75.0, 25.0],
    })
    with pytest.raises(ValueError, match="missing required pre-treatment columns"):
        audit_response_training_frame(frame)

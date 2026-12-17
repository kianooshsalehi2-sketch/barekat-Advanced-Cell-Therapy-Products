"""Strict research-data intake contracts for target-specific clinical cohorts.

These validators check cohort structure and assay semantics. They do not establish
clinical validity, regulatory suitability, or permission to use a dataset.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

CD19_REQUIRED_COLUMNS = {
    "Patient_ID",
    "Sample_ID",
    "Study_ID",
    "Center_ID",
    "Disease_Indication",
    "Specimen_Type",
    "Collection_Timepoint",
    "Days_From_Infusion",
    "CAR_Target",
    "CAR_Product",
    "CD19_Surface_Expression_Value",
    "CD19_Assay_Method",
    "CD19_Assay_Units",
    "CD19_Assay_Protocol",
    "Response_Definition",
    "Response_Assessment_Day",
    "Treatment_Response",
}

CD19_ALLOWED_SPECIMENS = {"tumor_biopsy", "tumor_tissue"}
CD19_ALLOWED_TIMEPOINTS = {"pre_lymphodepletion", "pre_infusion"}
CD19_ASSAY_METHOD = "flow_cytometry"
GENERIC_CAR_LABELS = {"CARv1", "CARv2", "CARv3"}


def validate_cd19_surface_expression_cohort(
    frame: pd.DataFrame, *, cohort_role: str = "development"
) -> dict:
    """Validate a single-study patient-level CD19 flow-cytometry cohort.

    One pre-treatment tumor sample per patient is required. Other assay modalities,
    post-infusion measurements, generic CAR simulator labels and missing values fail closed.
    """
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("Clinical cohort must be a non-empty pandas DataFrame")
    if frame.columns.duplicated().any():
        raise ValueError("Clinical cohort contains duplicate column names")

    missing = sorted(CD19_REQUIRED_COLUMNS.difference(frame.columns))
    if missing:
        raise ValueError(f"Clinical cohort is missing required columns: {missing}")

    data = frame.copy()
    text_columns = [
        "Patient_ID", "Sample_ID", "Study_ID", "Center_ID", "Disease_Indication",
        "Specimen_Type", "Collection_Timepoint", "CAR_Target", "CAR_Product",
        "CD19_Assay_Method", "CD19_Assay_Units", "CD19_Assay_Protocol", "Response_Definition",
    ]
    for column in text_columns:
        values = data[column].astype("string").str.strip()
        if values.isna().any() or values.eq("").any():
            raise ValueError(f"{column} must be present and non-empty for every row")
        data[column] = values

    if data["Patient_ID"].str.contains("@", regex=False).any():
        raise ValueError("Patient_ID must be a pseudonymous study key, not an email address")
    if data["Patient_ID"].duplicated().any():
        raise ValueError("Repeated patient samples require a prespecified patient-level policy")
    if data["Sample_ID"].duplicated().any():
        raise ValueError("Sample_ID values must be unique within the cohort")
    if data["Study_ID"].nunique() != 1:
        raise ValueError("Each intake file must represent exactly one source study")
    if data["Disease_Indication"].nunique() != 1:
        raise ValueError("Disease_Indication must be homogeneous within this cohort")
    if not data["CAR_Target"].eq("CD19").all():
        raise ValueError("This intake contract accepts only CD19-targeted CAR-T cohorts")
    if data["CAR_Product"].isin(GENERIC_CAR_LABELS).any():
        raise ValueError("CAR_Product must be an actual clinical product, not CARv1/v2/v3")
    if data["CAR_Product"].nunique() != 1:
        raise ValueError("Each CD19 intake cohort must contain exactly one CAR product")
    if data["Response_Definition"].nunique() != 1:
        raise ValueError("Each CD19 intake cohort must use exactly one response definition")
    if not data["Specimen_Type"].isin(CD19_ALLOWED_SPECIMENS).all():
        raise ValueError("CD19 surface expression must come from a tumor specimen")
    if not data["Collection_Timepoint"].isin(CD19_ALLOWED_TIMEPOINTS).all():
        raise ValueError("Only pre-lymphodepletion or pre-infusion samples are accepted")
    if not data["CD19_Assay_Method"].eq(CD19_ASSAY_METHOD).all():
        raise ValueError("Only flow_cytometry is accepted; RNA-seq and IHC remain separate tracks")
    if data["CD19_Assay_Units"].nunique() != 1:
        raise ValueError("Each CD19 cohort must use one explicit source-defined flow-cytometry unit")
    if data["CD19_Assay_Protocol"].nunique() != 1:
        raise ValueError("Each CD19 cohort must use one documented flow-cytometry assay protocol")
    if data["Collection_Timepoint"].nunique() != 1:
        raise ValueError("Each CD19 cohort must use one pre-treatment collection timepoint")

    days = pd.to_numeric(data["Days_From_Infusion"], errors="coerce")
    expression = pd.to_numeric(data["CD19_Surface_Expression_Value"], errors="coerce")
    assessment_day = pd.to_numeric(data["Response_Assessment_Day"], errors="coerce")
    labels = pd.to_numeric(data["Treatment_Response"], errors="coerce")
    numeric = np.column_stack(
        [days.to_numpy(), expression.to_numpy(), assessment_day.to_numpy(), labels.to_numpy()]
    )
    if not np.isfinite(numeric).all():
        raise ValueError("Clinical time, antigen and outcome fields must be finite numeric values")
    if (days > 0).any():
        raise ValueError("CD19 tumor measurements must be collected before CAR-T infusion")
    units = str(data["CD19_Assay_Units"].iloc[0]).casefold()
    if "percent" in units or units in {"%", "percentage"}:
        if ((expression < 0) | (expression > 100)).any():
            raise ValueError("CD19 percent-based flow values must be within 0-100")
    elif units in {"mfi", "normalized_mfi", "fluorescence_intensity", "molecules_per_cell"}:
        # Keep source-defined intensity/density scales in their original units.
        # Do not impose a percentage range or convert between assay scales.
        if (expression < 0).any():
            raise ValueError("CD19 intensity/density values must be non-negative")
    else:
        # Unknown source units are retained as an explicit scale; only finite
        # numeric values are required. The exact same units must be used in both
        # development and external cohorts.
        pass
    if (assessment_day <= 0).any():
        raise ValueError("Response_Assessment_Day must be a positive post-infusion day")
    if assessment_day.nunique() != 1:
        raise ValueError("Each CD19 intake cohort must use one response assessment day")
    if not set(labels.unique()).issubset({0, 1}) or labels.nunique() != 2:
        raise ValueError("Treatment_Response must contain both binary classes 0 and 1")

    return {
        "cohort_role": cohort_role,
        "rows": int(len(data)),
        "unique_patients": int(data["Patient_ID"].nunique()),
        "unique_samples": int(data["Sample_ID"].nunique()),
        "study_id": str(data["Study_ID"].iloc[0]),
        "centers": sorted(data["Center_ID"].unique().tolist()),
        "disease_indication": str(data["Disease_Indication"].iloc[0]),
        "car_products": sorted(data["CAR_Product"].unique().tolist()),
        "target": "CD19",
        "assay_method": CD19_ASSAY_METHOD,
        "assay_units": str(data["CD19_Assay_Units"].iloc[0]),
        "assay_protocol": str(data["CD19_Assay_Protocol"].iloc[0]),
        "timepoints": sorted(data["Collection_Timepoint"].unique().tolist()),
        "response_definition": sorted(data["Response_Definition"].unique().tolist()),
        "response_counts": {
            "non_responder": int((labels == 0).sum()),
            "responder": int((labels == 1).sum()),
        },
        "schema_compatible": True,
        "clinical_validity_established": False,
        "clinical_use_allowed": False,
        "note": (
            "Schema and assay-intake checks only. No predictive performance, "
            "clinical validity, data-use permission or release approval is implied."
        ),
    }


def validate_independent_cd19_cohorts(
    development: pd.DataFrame, external: pd.DataFrame
) -> dict:
    """Check that development and external CD19 cohorts are genuinely independent.

    This is an input-eligibility gate only. It does not fit a model or calculate
    external validation metrics.
    """
    dev = validate_cd19_surface_expression_cohort(
        development, cohort_role="development"
    )
    ext = validate_cd19_surface_expression_cohort(
        external, cohort_role="external_validation"
    )

    dev_patients = set(development["Patient_ID"].astype(str))
    ext_patients = set(external["Patient_ID"].astype(str))
    overlap = sorted(dev_patients.intersection(ext_patients))
    if overlap:
        raise ValueError(f"Patient leakage across cohorts: {len(overlap)} shared identifiers")
    if dev["study_id"] == ext["study_id"]:
        raise ValueError("External validation must come from a different source study")
    shared_centers = sorted(set(dev["centers"]).intersection(ext["centers"]))
    if shared_centers:
        raise ValueError("External validation centers must be disjoint from development centers")
    for field in (
        "disease_indication", "car_products", "target", "assay_method",
        "assay_units", "assay_protocol", "timepoints", "response_definition",
    ):
        if dev[field] != ext[field]:
            raise ValueError(f"Development and external cohorts differ on {field}")

    return {
        "structural_compatibility_passed": True,
        "eligible_for_independent_validation": False,
        "development": dev,
        "external_validation": ext,
        "patient_identifier_overlap": 0,
        "study_overlap": False,
        "center_overlap": False,
        "assay_endpoint_product_compatibility_passed": True,
        "cross_study_identity_crosswalk_required": True,
        "cross_study_identity_independence_verified": False,
        "validation_metrics_calculated": False,
        "clinical_validity_established": False,
        "clinical_use_allowed": False,
        "note": (
            "Structural checks passed only. Direct patient-ID overlap is zero, but IDs may be "
            "study-local; validation eligibility remains false until an approved cross-study "
            "identity crosswalk verifies no repeated participants. A locked model, "
            "prespecified analysis plan, metrics and clinical review are still required."
        ),
    }


# Exact, legacy-v2 clinical intake contract. This is deliberately separate from
# the CD19 successor contract above. Passing it proves field/assay completeness,
# not the biological validity of the legacy model's feature semantics.
V2_ANTIGEN_COLUMNS = (
    "HER2_Expression",
    "EGFR_Expression",
    "PD-L1_Expression",
    "CD19_Expression",
    "CD20_Expression",
    "BCMA_Expression",
    "MUC1_Expression",
    "CEA_Expression",
)
V2_HLA_COLUMNS = ("HLA_A0201", "HLA_DRB10101")
V2_REQUIRED_METADATA = {
    "Patient_ID", "Sample_ID", "Study_ID", "Center_ID", "Disease_Indication",
    "Specimen_Type", "Collection_Timepoint", "Days_From_Infusion",
    "Antigen_Assay_Method", "Antigen_Assay_Units", "Antigen_Assay_Protocol",
    "HLA_Assay_Method", "HLA_Assay_Protocol", "CAR_Product",
    "CAR_Construct_ID", "CAR_Targets", "CAR_Model_Class",
    "CAR_Class_Mapping_Status", "CAR_Class_Mapping_Reference",
    "Response_Definition", "Response_Assessment_Day", "Treatment_Response",
}
V2_ALLOWED_CAR_CLASSES = {"CARv1", "CARv2", "CARv3"}
V2_ALLOWED_ANTIGEN_UNITS = {"percent_positive_tumor_cells", "percent_positive_cells"}
V2_ALLOWED_HLA_METHODS = {"sequence_based_genotyping", "ngs_hla_typing", "validated_hla_typing"}


def validate_legacy_v2_clinical_cohort(
    frame: pd.DataFrame, *, cohort_role: str = "development"
) -> dict:
    """Fail-closed intake check for the exact legacy v2 feature and metadata contract.

    This checks whether all required measurements can be supplied without conversion
    or imputation. It does NOT establish that v2's maximum-across-antigens feature is
    biologically appropriate, retrain the synthetic artifact, or prove clinical validity.
    """
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("v2 clinical cohort must be a non-empty pandas DataFrame")
    if frame.columns.duplicated().any():
        raise ValueError("v2 clinical cohort contains duplicate column names")

    required = set(V2_ANTIGEN_COLUMNS) | set(V2_HLA_COLUMNS) | V2_REQUIRED_METADATA
    missing = sorted(required.difference(frame.columns))
    if missing:
        raise ValueError(f"v2 clinical cohort is missing required columns: {missing}")

    data = frame.copy()
    text_columns = sorted(
        V2_REQUIRED_METADATA
        - {"Days_From_Infusion", "Response_Assessment_Day", "Treatment_Response"}
    )
    for column in text_columns:
        values = data[column].astype("string").str.strip()
        if values.isna().any() or values.eq("").any():
            raise ValueError(f"{column} must be present and non-empty for every patient")
        data[column] = values

    if data["Patient_ID"].str.contains("@", regex=False).any():
        raise ValueError("Patient_ID must be pseudonymous; direct identifiers are not accepted")
    if data["Patient_ID"].duplicated().any():
        raise ValueError("Exactly one prespecified pre-treatment sample per patient is required")
    if data["Sample_ID"].duplicated().any():
        raise ValueError("Sample_ID values must be unique within the cohort")
    for field in ("Study_ID", "Disease_Indication", "CAR_Product", "CAR_Construct_ID",
                  "CAR_Targets", "CAR_Model_Class", "CAR_Class_Mapping_Reference",
                  "Antigen_Assay_Method", "Antigen_Assay_Units", "Antigen_Assay_Protocol",
                  "HLA_Assay_Method", "HLA_Assay_Protocol", "Response_Definition",
                  "Response_Assessment_Day", "Collection_Timepoint"):
        if data[field].nunique(dropna=False) != 1:
            raise ValueError(f"Each v2 cohort must use one consistent {field}")

    if not data["Specimen_Type"].isin({"tumor_biopsy", "tumor_tissue"}).all():
        raise ValueError("All eight antigen measurements must come from pretreatment tumor tissue")
    if not data["Collection_Timepoint"].isin({"pre_lymphodepletion", "pre_infusion"}).all():
        raise ValueError("v2 intake accepts only pre-lymphodepletion or pre-infusion samples")
    if not data["Antigen_Assay_Method"].eq("flow_cytometry").all():
        raise ValueError("v2 antigen inputs require direct flow-cytometry surface measurements")
    if not data["Antigen_Assay_Units"].isin(V2_ALLOWED_ANTIGEN_UNITS).all():
        raise ValueError(
            "v2 currently expects percentage-positive surface values; molecules/cell, MFI, "
            "IHC scores and RNA counts are not interchangeable with this scale"
        )
    targets = set(str(data["CAR_Targets"].iloc[0]).split(";"))
    targets = {target.strip() for target in targets if target.strip()}
    if not targets or not targets.issubset({name.removesuffix("_Expression") for name in V2_ANTIGEN_COLUMNS}):
        raise ValueError("CAR_Targets must identify one or more targets represented in the v2 antigen panel")
    if not data["CAR_Model_Class"].isin(V2_ALLOWED_CAR_CLASSES).all():
        raise ValueError("CAR_Model_Class must be one of the legacy v2 simulator categories")
    if not data["CAR_Class_Mapping_Status"].eq("verified").all():
        raise ValueError("Actual CAR product-to-v2-class mapping must be source-verified")
    if not data["HLA_Assay_Method"].isin(V2_ALLOWED_HLA_METHODS).all():
        raise ValueError("HLA fields require sequence-based genotype typing, never RNA expression")

    numeric_columns = list(V2_ANTIGEN_COLUMNS) + list(V2_HLA_COLUMNS) + [
        "Days_From_Infusion", "Response_Assessment_Day", "Treatment_Response"
    ]
    numeric = data[numeric_columns].apply(pd.to_numeric, errors="coerce")
    if not np.isfinite(numeric.to_numpy(dtype=float)).all():
        raise ValueError("All v2 antigen, HLA, timing and outcome values must be finite numeric values")
    for column in V2_ANTIGEN_COLUMNS:
        values = numeric[column]
        if ((values < 0) | (values > 100)).any():
            raise ValueError(f"{column} must be a measured percentage in the 0-100 range")
    for column in V2_HLA_COLUMNS:
        if not set(numeric[column].unique()).issubset({0.0, 1.0, 2.0}):
            raise ValueError(f"{column} must be a sequence-based genotype dosage of 0, 1 or 2")
    if (numeric["Days_From_Infusion"] > 0).any():
        raise ValueError("All v2 tumor samples must be collected before CAR-T infusion")
    if (numeric["Response_Assessment_Day"] <= 0).any():
        raise ValueError("Response_Assessment_Day must be a positive post-infusion day")
    if not set(numeric["Treatment_Response"].unique()).issubset({0.0, 1.0}) or numeric["Treatment_Response"].nunique() != 2:
        raise ValueError("Treatment_Response must contain both binary classes 0 and 1")

    return {
        "cohort_role": cohort_role,
        "rows": int(len(data)),
        "unique_patients": int(data["Patient_ID"].nunique()),
        "study_id": str(data["Study_ID"].iloc[0]),
        "centers": sorted(data["Center_ID"].unique().tolist()),
        "disease_indication": str(data["Disease_Indication"].iloc[0]),
        "car_product": str(data["CAR_Product"].iloc[0]),
        "car_construct_id": str(data["CAR_Construct_ID"].iloc[0]),
        "car_targets": sorted(targets),
        "car_model_class": str(data["CAR_Model_Class"].iloc[0]),
        "antigen_assay_method": "flow_cytometry",
        "antigen_assay_units": str(data["Antigen_Assay_Units"].iloc[0]),
        "antigen_assay_protocol": str(data["Antigen_Assay_Protocol"].iloc[0]),
        "hla_assay_method": str(data["HLA_Assay_Method"].iloc[0]),
        "hla_assay_protocol": str(data["HLA_Assay_Protocol"].iloc[0]),
        "response_definition": str(data["Response_Definition"].iloc[0]),
        "response_assessment_day": int(numeric["Response_Assessment_Day"].iloc[0]),
        "antigen_fields_complete": True,
        "hla_genotype_fields_complete": True,
        "actual_product_mapping_attested": True,
        "legacy_v2_schema_complete": True,
        "legacy_v2_biological_semantics_validated": False,
        "independent_clinical_validation_performed": False,
        "clinical_use_allowed": False,
        "research_only": True,
        "blocking_semantic_issue": (
            "Legacy v2 aggregates the maximum of eight unrelated antigens and does not "
            "condition that value on the cognate target/construct. A schema-complete cohort "
            "would still not validate that feature design for conventional single-target CARs."
        ),
        "note": (
            "Schema-completeness check only. No model fitting, external performance metric, "
            "independence claim, clinical validity or clinical-use authorization is implied."
        ),
    }


def validate_independent_v2_cohorts(
    development: pd.DataFrame,
    external: pd.DataFrame,
    *,
    identity_attestation_reference: str | None = None,
    identity_attestation_issuer: str | None = None,
) -> dict:
    """Check cohort structure for a locked v2 evaluation; identity proof remains external."""
    dev = validate_legacy_v2_clinical_cohort(development, cohort_role="development")
    ext = validate_legacy_v2_clinical_cohort(external, cohort_role="external_validation")

    overlap = set(development["Patient_ID"].astype(str)).intersection(
        set(external["Patient_ID"].astype(str))
    )
    if overlap:
        raise ValueError(f"Patient leakage across v2 cohorts: {len(overlap)} shared identifiers")
    if dev["study_id"] == ext["study_id"]:
        raise ValueError("v2 external validation must use a different source study")
    if set(dev["centers"]).intersection(ext["centers"]):
        raise ValueError("v2 external validation centers must be disjoint")
    compare_fields = (
        "disease_indication", "car_product", "car_construct_id", "car_targets",
        "car_model_class", "antigen_assay_method", "antigen_assay_units",
        "antigen_assay_protocol", "hla_assay_method", "hla_assay_protocol",
        "response_definition", "response_assessment_day",
    )
    for field in compare_fields:
        if dev[field] != ext[field]:
            raise ValueError(f"Development and external v2 cohorts differ on {field}")

    attested = bool(
        identity_attestation_reference
        and identity_attestation_reference.strip()
        and identity_attestation_issuer
        and identity_attestation_issuer.strip()
    )
    return {
        "structural_compatibility_passed": True,
        "patient_identifier_overlap": 0,
        "study_overlap": False,
        "center_overlap": False,
        "cross_study_identity_attestation_required": True,
        "cross_study_identity_attestation_supplied": attested,
        "identity_attestation_reference": identity_attestation_reference if attested else None,
        "identity_attestation_issuer": identity_attestation_issuer if attested else None,
        "identity_attestation_cryptographically_verified": False,
        "eligible_for_locked_external_evaluation": False,
        "legacy_v2_biological_semantics_validated": False,
        "validation_metrics_calculated": False,
        "clinical_validity_established": False,
        "clinical_use_allowed": False,
        "development": dev,
        "external_validation": ext,
        "note": (
            "Schema and cohort-structure checks passed. This function never marks v2 "
            "clinically validated. Identity-attestation metadata is recorded but not "
            "authenticated here; an approved steward attestation and independent review "
            "are required before the external dataset is unlocked."
        ),
    }

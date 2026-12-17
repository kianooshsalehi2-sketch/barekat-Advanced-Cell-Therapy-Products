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

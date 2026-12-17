"""Fail-closed model-use and clinical-release governance."""
from __future__ import annotations
from typing import Any

CLINICAL_USE_NOTICE = (
    "RESEARCH ONLY: CellForge v2 has not been validated on an independent, "
    "feature-compatible patient cohort or clinically validated. Outputs are "
    "exploratory simulations only and must not be used for diagnosis, treatment "
    "selection, CAR-T dose selection, or clinical management of CRS, ICANS or ICAHT."
)
PRODUCTION_APPROVAL_FIELDS = (
    "independent_validation_passed",
    "feature_schema_compatibility_passed",
    "clinical_endpoint_validation_passed",
    "crs_icans_icaht_validation_passed",
    "clinical_safety_review_passed",
    "human_factors_validation_passed",
    "regulatory_review_passed",
)

def assert_production_approval(version: str, metrics: dict[str, Any]) -> None:
    """Reject model release unless all model-specific scientific and governance gates pass."""
    if version.strip().lower() == "v2":
        raise ValueError("CellForge model v2 is locked to research_only and cannot be promoted to production or clinical decision support.")
    if metrics.get("data_provenance") != "real_research":
        raise ValueError("Production promotion requires real_research data provenance")
    missing = [field for field in PRODUCTION_APPROVAL_FIELDS if metrics.get(field) is not True]
    if missing:
        raise ValueError("Production promotion blocked: independent validation and clinical governance approvals are incomplete: " + ", ".join(missing))
    approval = metrics.get("governance_approval_reference")
    if not isinstance(approval, str) or not approval.strip():
        raise ValueError("Production promotion requires a governance_approval_reference")

def model_governance(registry: dict[str, Any] | None = None, version: str | None = None) -> dict[str, Any]:
    """Return user-visible restrictions for the selected model."""
    registry = registry or {"production_version": None, "versions": []}
    entries = registry.get("versions", [])
    selected = version or registry.get("production_version") or (entries[-1].get("version") if entries else "v2")
    entry = next((item for item in entries if item.get("version") == selected), {})
    metrics = entry.get("metrics", {})
    released = (
        selected.strip().lower() != "v2"
        and registry.get("production_version") == selected
        and entry.get("status") == "production"
        and all(metrics.get(field) is True for field in PRODUCTION_APPROVAL_FIELDS)
        and bool(metrics.get("governance_approval_reference"))
    )
    return {
        "model_version": selected,
        "model_status": "production" if released else "research_only",
        "production_version": registry.get("production_version"),
        "production_eligible": released,
        "clinical_use_allowed": released,
        "treatment_decision_support_allowed": released,
        "research_only": not released,
        "biological_validation_status": "approved" if released else "not_established",
        "clinical_validation_status": "approved" if released else "not_established",
        "independent_external_validation_status": "approved" if released else "not_established",
        "release_blocked": not released,
        "notice": CLINICAL_USE_NOTICE if not released else "Model release gates are recorded; applicable institutional and regulatory controls still apply.",
    }

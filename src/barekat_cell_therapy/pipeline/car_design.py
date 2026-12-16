"""Build a parameterized CAR construct template with explicit evidence limits."""

from __future__ import annotations

import uuid

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY


def design_car(
    patient_id: str,
    target_antigen: str,
    car_version: str | None = None,
    costimulatory_domains: list[str] | None = None,
) -> dict:
    """Build a research template; no sequence-level or affinity calculation is performed."""
    settings = get_settings()
    version = car_version or settings.default_car_version
    domains = costimulatory_domains or ["CD28", "4-1BB"]
    design_id = f"CAR_{uuid.uuid4().hex[:12].upper()}"

    return {
        "design_id": design_id,
        "patient_id": patient_id,
        "target_antigen": target_antigen,
        "car_version": version,
        # Affinity is intentionally unknown until a sequence-specific model or
        # experimental measurement is integrated. Do not present a version score as affinity.
        "scfv_affinity": None,
        "scfv_affinity_evidence_status": "not_measured_or_computed",
        "costimulatory_domains": domains,
        "hinge": "CD8α",
        "transmembrane": "CD8α",
        "signaling_domain": "CD3ζ",
        "expected_efficacy": CAR_EFFICIENCY.get(version, 0.7),
        "expected_efficacy_evidence_status": "synthetic_heuristic_not_biological_validation",
        "structure": {
            "extracellular": f"anti-{target_antigen} scFv",
            "hinge": "CD8α",
            "transmembrane": "CD8α",
            "costimulatory": "+".join(domains),
            "signaling": "CD3ζ",
            "design_evidence_status": "parameter_template_not_molecularly_validated",
            "sequence_level_analysis": False,
            "binding_affinity_measured": False,
            "clinical_use": False,
        },
    }

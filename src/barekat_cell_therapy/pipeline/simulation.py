"""Simulate therapeutic response and adverse effects."""

from __future__ import annotations

import uuid

import numpy as np

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.data.synthetic import CAR_EFFICIENCY, TIME_POINTS
from barekat_cell_therapy.ml.explainability import explain_prediction
from barekat_cell_therapy.ml.predictor import (
    IncompleteV2FeatureSetError,
    predict_response,
)


def _heuristic_probability(
    target_antigen: str,
    car_version: str,
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    dose_cells: float,
) -> tuple[float, float]:
    """Unvalidated research heuristic; HLA is not used as a generic CAR boost."""
    _ = hla_profile  # Preserved in the call contract for backwards compatibility.
    expr = antigen_expression.get(target_antigen, 0.0)
    base = CAR_EFFICIENCY.get(car_version, 0.7) * (expr / 100.0)
    dose_factor = float(np.clip(np.log10(max(dose_cells, 1)) / 8.0, 0.7, 1.2))
    response_prob = float(np.clip(base * dose_factor, 0.05, 0.98))
    return response_prob, dose_factor


def simulate_therapy(
    patient_id: str,
    design_id: str,
    target_antigen: str,
    car_version: str,
    antigen_expression: dict[str, float],
    hla_profile: dict[str, int],
    dose_cells: float = 1e8,
    horizon_days: int | None = None,
    seed: int | None = None,
) -> dict:
    """Run an explicitly research-only model or heuristic simulation."""
    settings = get_settings()
    rng = np.random.default_rng(seed)
    horizon = horizon_days or settings.simulation_horizon_days

    try:
        ml_result = predict_response(antigen_expression, hla_profile, car_version)
    except IncompleteV2FeatureSetError:
        # Sparse clinical records may support a target-only simulation but cannot
        # be passed to v2. This fallback is explicitly not a clinical prediction.
        ml_result = None
        incomplete_v2_inputs = True
    else:
        incomplete_v2_inputs = False

    dose_factor = float(np.clip(np.log10(max(dose_cells, 1)) / 8.0, 0.7, 1.2))

    if ml_result is not None:
        response_prob = float(np.clip(ml_result["response_probability"] * dose_factor, 0.05, 0.98))
        predicted_response = bool(response_prob >= 0.5)
        explanation = explain_prediction(
            ml_result["model"],
            ml_result["feature_columns"],
            ml_result["features"],
            model_version=ml_result["model_version"],
        )
        explanation_payload = explanation.model_dump()
        inference_source = "ml_model_research_only"
    else:
        response_prob, dose_factor = _heuristic_probability(
            target_antigen, car_version, antigen_expression, hla_profile, dose_cells
        )
        predicted_response = bool(rng.random() < response_prob)
        expr = antigen_expression.get(target_antigen, 0.0)
        explanation_payload = {
            "model_version": "heuristic",
            "predicted_outcome": "responder" if predicted_response else "non_responder",
            "confidence": round(response_prob if predicted_response else 1 - response_prob, 3),
            "top_features": [
                {
                    "feature": f"{target_antigen}_Expression",
                    "value": expr,
                    "contribution": round(expr / 100 * 0.4, 3),
                    "direction": "positive" if expr > 30 else "negative",
                },
                {
                    "feature": "car_efficacy",
                    "value": CAR_EFFICIENCY.get(car_version, 0.7),
                    "contribution": round(CAR_EFFICIENCY.get(car_version, 0.7) * 0.35, 3),
                    "direction": "positive",
                },
            ],
            "method": "unvalidated_heuristic",
            "reason": (
                "incomplete_v2_input_contract"
                if incomplete_v2_inputs
                else "v2_model_artifact_unavailable"
            ),
        }
        inference_source = (
            "heuristic_incomplete_v2_inputs_research_only"
            if incomplete_v2_inputs else "heuristic_research_only"
        )

    if predicted_response and response_prob > settings.crs_risk_threshold:
        crs_grade = int(rng.choice([0, 1, 2, 3, 4], p=[0.3, 0.3, 0.2, 0.15, 0.05]))
    else:
        crs_grade = int(rng.choice([0, 1, 2], p=[0.7, 0.2, 0.1]))

    neurotoxicity_risk = 0.3 if crs_grade >= 3 else 0.05

    days = [d for d in TIME_POINTS if d <= horizon]
    longitudinal = []
    still_responding = predicted_response
    for day in days:
        if still_responding:
            relapse_prob = 0.02 * (day / 30) * (1 - response_prob)
            if rng.random() < relapse_prob:
                still_responding = False
        tumor = (
            100.0 * (1 - response_prob)
            if not still_responding
            else max(5.0, 100 * (1 - response_prob * day / horizon))
        )
        longitudinal.append(
            {
                "day": day,
                "response": still_responding,
                "tumor_burden_pct": round(float(tumor), 2),
            }
        )

    efficacy = response_prob * (1 - crs_grade / 10)
    safety = 1.0 - (crs_grade / 4.0) * 0.5 - neurotoxicity_risk * 0.3
    return {
        "simulation_id": f"SIM_{uuid.uuid4().hex[:12].upper()}",
        "patient_id": patient_id,
        "design_id": design_id,
        "status": "completed",
        "response_probability": round(response_prob, 3),
        "predicted_response": predicted_response,
        "crs_grade": crs_grade,
        "neurotoxicity_risk": round(neurotoxicity_risk, 3),
        "efficacy_score": round(float(efficacy), 3),
        "safety_score": round(float(np.clip(safety, 0, 1)), 3),
        "longitudinal": longitudinal,
        "explanation": explanation_payload,
        "clinical_narrative": None,
        "inference_source": inference_source,
        "research_only": True,
        "clinical_use_allowed": False,
        "treatment_decision_support_allowed": False,
        "validation_status": "not_established",
        "use_notice": (
            "RESEARCH ONLY: exploratory simulation or unvalidated heuristic output; "
            "not validated for diagnosis, treatment selection, CAR-T dosing, or "
            "CRS/ICANS/ICAHT clinical management."
        ),
    }

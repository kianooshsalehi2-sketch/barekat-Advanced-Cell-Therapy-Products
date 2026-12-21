"""ML evaluation and registry endpoints with a deterministic synthetic demo dataset."""

from typing import Literal

from fastapi import APIRouter, Depends

from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import EvaluationResponse, ModelRegistryResponse

router = APIRouter()


@router.get("/ml/registry", response_model=ModelRegistryResponse)
def get_registry(_: User | None = Depends(require_role("viewer"))) -> ModelRegistryResponse:
    reg = load_registry()
    return ModelRegistryResponse(
        production_version=reg.get("production_version", "v1"),
        versions=reg.get("versions", []),
    )


@router.post("/ml/evaluate", response_model=EvaluationResponse)
def evaluate(
    dataset_id: Literal["synthetic_validation_demo"] = "synthetic_validation_demo",
    _: User | None = Depends(require_role("scientist")),
) -> EvaluationResponse:
    """Evaluate the pipeline using a synthetic cohort only.

    No caller-supplied path is accepted. This operation does not constitute clinical
    validation and does not read real patient data.
    """
    df = generate_cell_therapy_data(n_patients=300, seed=42)
    return EvaluationResponse(**evaluate_response_model(df))

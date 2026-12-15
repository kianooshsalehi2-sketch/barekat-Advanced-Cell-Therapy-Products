"""ML evaluation and registry endpoints."""

from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import EvaluationResponse, ModelRegistryResponse

router = APIRouter()
DATASET_ROOT = Path(__file__).resolve().parents[4] / "data" / "raw"


def _resolve_evaluation_dataset(csv_path: str | None) -> Path:
    """Resolve an evaluation CSV strictly inside the application's raw-data directory."""
    requested = Path(csv_path or "synthetic_patients.csv")
    candidate = requested if requested.is_absolute() else DATASET_ROOT / requested
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=404, detail="Evaluation dataset was not found.") from exc

    try:
        resolved.relative_to(DATASET_ROOT.resolve())
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="Evaluation dataset must be located inside the configured raw-data directory.",
        ) from exc

    if resolved.suffix.casefold() != ".csv" or not resolved.is_file():
        raise HTTPException(
            status_code=400,
            detail="Evaluation dataset must be a regular CSV file.",
        )
    return resolved


@router.get("/ml/registry", response_model=ModelRegistryResponse)
def get_registry(_: User | None = Depends(require_role("viewer"))) -> ModelRegistryResponse:
    reg = load_registry()
    return ModelRegistryResponse(
        production_version=reg.get("production_version"),
        versions=reg.get("versions", []),
    )


@router.post("/ml/evaluate", response_model=EvaluationResponse)
def evaluate(
    csv_path: str | None = None,
    _: User | None = Depends(require_role("scientist")),
) -> EvaluationResponse:
    path = _resolve_evaluation_dataset(csv_path)
    df = pd.read_csv(path)
    result = evaluate_response_model(df)
    return EvaluationResponse(**result)

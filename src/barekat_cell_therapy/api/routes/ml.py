"""ML evaluation and registry endpoints."""

from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.rbac import require_role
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
    csv_path: str | None = None,
    _: User | None = Depends(require_role("scientist")),
) -> EvaluationResponse:
    settings = get_settings()
    dataset_root = Path(settings.dataset_dir).resolve()
    requested = Path(csv_path or "data/raw/synthetic_patients.csv")
    path = requested.resolve() if requested.is_absolute() else (Path.cwd() / requested).resolve()
    if not path.is_relative_to(dataset_root):
        raise HTTPException(status_code=400, detail="Dataset path is outside the approved data directory")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Dataset not found")
    if path.suffix.lower() != ".csv":
        raise HTTPException(status_code=415, detail="Only CSV datasets are supported")
    if path.stat().st_size > settings.max_dataset_bytes:
        raise HTTPException(status_code=413, detail="Dataset exceeds the configured size limit")
    try:
        df = pd.read_csv(path)
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Dataset could not be parsed as a valid CSV") from exc
    result = evaluate_response_model(df)
    return EvaluationResponse(**result)

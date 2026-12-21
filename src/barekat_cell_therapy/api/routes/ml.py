"""ML evaluation and registry endpoints with a server-side dataset allow-list."""

from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import EvaluationResponse, ModelRegistryResponse

router = APIRouter()
REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
DATASET_ALLOWLIST = {
    "synthetic_patients": REPOSITORY_ROOT / "data" / "raw" / "synthetic_patients.csv",
}


@router.get("/ml/registry", response_model=ModelRegistryResponse)
def get_registry(_: User | None = Depends(require_role("viewer"))) -> ModelRegistryResponse:
    reg = load_registry()
    return ModelRegistryResponse(
        production_version=reg.get("production_version", "v1"),
        versions=reg.get("versions", []),
    )


@router.post("/ml/evaluate", response_model=EvaluationResponse)
def evaluate(
    dataset_id: Literal["synthetic_patients"] = "synthetic_patients",
    _: User | None = Depends(require_role("scientist")),
) -> EvaluationResponse:
    path = DATASET_ALLOWLIST[dataset_id].resolve()
    if not path.is_relative_to(REPOSITORY_ROOT):
        raise HTTPException(status_code=400, detail="Dataset identifier is not permitted")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Approved evaluation dataset is unavailable")
    try:
        df = pd.read_csv(path)
        result = evaluate_response_model(df)
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        raise HTTPException(status_code=422, detail="Approved evaluation dataset could not be read") from exc
    return EvaluationResponse(**result)

"""ML evaluation, registry and public model-use governance endpoints."""

from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status

from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.governance import model_governance
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import EvaluationResponse, ModelRegistryResponse

router = APIRouter()

MAX_DATASET_BYTES = 25 * 1024 * 1024
MAX_DATASET_ROWS = 100_000


@router.get("/ml/governance")
def get_model_governance() -> dict:
    """Public, non-patient-specific statement of the model's permitted use."""
    return model_governance(load_registry())


@router.get("/ml/registry", response_model=ModelRegistryResponse)
def get_registry(_: User | None = Depends(require_role("scientist"))) -> ModelRegistryResponse:
    reg = load_registry()
    selected = reg.get("production_version") or "v2"
    return ModelRegistryResponse(
        production_version=reg.get("production_version"),
        versions=reg.get("versions", []),
        governance=model_governance(reg, version=selected),
    )


@router.post("/ml/evaluate", response_model=EvaluationResponse)
def evaluate(
    csv_path: str | None = None,
    _: User | None = Depends(require_role("scientist")),
) -> EvaluationResponse:
    """Evaluate only CSV datasets explicitly stored beneath data/raw."""
    data_root = (Path.cwd() / "data" / "raw").resolve()
    requested = Path(csv_path) if csv_path else Path("synthetic_patients.csv")
    if requested.is_absolute():
        path = requested.resolve()
    elif requested.parts[:2] == ("data", "raw"):
        path = (Path.cwd() / requested).resolve()
    else:
        path = (data_root / requested).resolve()
    try:
        path.relative_to(data_root)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dataset path must be inside data/raw",
        ) from exc
    if path.suffix.lower() != ".csv":
        raise HTTPException(status_code=422, detail="Only CSV datasets are supported")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Dataset not found")
    if path.stat().st_size > MAX_DATASET_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Dataset exceeds the maximum permitted size",
        )
    try:
        frame = pd.read_csv(path, nrows=MAX_DATASET_ROWS + 1)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail="Dataset is not a valid CSV file") from None
    if len(frame) > MAX_DATASET_ROWS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Dataset exceeds the maximum permitted row count",
        )
    return EvaluationResponse(**evaluate_response_model(frame))

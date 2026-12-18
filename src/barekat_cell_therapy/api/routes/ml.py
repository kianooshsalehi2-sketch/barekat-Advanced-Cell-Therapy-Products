"""ML evaluation, registry and public model-use governance endpoints."""

from pathlib import Path

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.ml.evaluation import evaluate_response_model
from barekat_cell_therapy.ml.governance import model_governance
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import EvaluationResponse, ModelRegistryResponse

router = APIRouter()

MAX_EVALUATION_CSV_BYTES = 10 * 1024 * 1024
MAX_EVALUATION_ROWS = 50_000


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
    csv_path: str | None = Query(default=None, max_length=512),
    _: User | None = Depends(require_role("scientist")),
) -> EvaluationResponse:
    """Evaluate only bounded CSV datasets explicitly stored beneath data/raw."""
    data_root = (Path(get_settings().data_root).resolve() / "raw").resolve()
    requested = Path(csv_path) if csv_path else Path("synthetic_patients.csv")
    if requested.is_absolute():
        path = requested.resolve()
    elif requested.parts[:2] == ("data", "raw"):
        path = (Path(get_settings().data_root).resolve().parent / requested).resolve()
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
    try:
        file_size = path.stat().st_size
    except OSError:
        raise HTTPException(status_code=404, detail="Dataset not found") from None
    if file_size > MAX_EVALUATION_CSV_BYTES:
        raise HTTPException(status_code=413, detail="Dataset exceeds the 10 MiB evaluation limit")

    try:
        frame = pd.read_csv(path, nrows=MAX_EVALUATION_ROWS + 1)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError, OSError):
        raise HTTPException(
            status_code=422,
            detail="Dataset is not a readable CSV file",
        ) from None
    if len(frame) > MAX_EVALUATION_ROWS:
        raise HTTPException(
            status_code=413,
            detail="Dataset exceeds the 50000-row evaluation limit",
        )
    try:
        metrics = evaluate_response_model(frame)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(
            status_code=422,
            detail="Dataset does not satisfy the response-model evaluation contract",
        ) from None
    return EvaluationResponse(**metrics)

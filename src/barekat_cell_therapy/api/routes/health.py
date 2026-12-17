"""Health check endpoints."""

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from barekat_cell_therapy import __version__
from barekat_cell_therapy.core.database import engine
from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.ml.predictor import load_response_model
from barekat_cell_therapy.ml.governance import model_governance
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.core.storage import get_storage
from barekat_cell_therapy.schemas import HealthResponse

router = APIRouter()



def _check_model() -> str:
    settings = get_settings()
    try:
        bundle = load_response_model()
        if bundle is None:
            return "unavailable"
        actual_version = bundle.get("metrics", {}).get("model_version")
        expected_version = settings.response_model.rsplit("_", 1)[-1].removesuffix(".pkl")
        if actual_version != expected_version:
            return "version_mismatch"
        governance = model_governance(load_registry(), version=actual_version)
        return "healthy" if governance["clinical_use_allowed"] else "research_only"
    except Exception:
        return "unhealthy"

def _check_storage() -> str:
    settings = get_settings()
    if settings.storage_backend == "local":
        return "local"
    try:
        storage = get_storage()
        if storage.client is None:
            return "unavailable"
        storage.client.head_bucket(Bucket=storage.bucket)
        return "healthy"
    except Exception:
        return "unhealthy"

def _check_database() -> str:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "healthy"
    except Exception:
        return "unhealthy"


@router.get("/health/live")
def liveness() -> dict:
    return {"status": "alive", "version": __version__}


@router.get("/health/ready")
def readiness(response: Response) -> dict:
    settings = get_settings()
    db_status = _check_database()
    model_status = _check_model()
    storage_status = _check_storage()
    strict_services = settings.app_env in {"staging", "production"}
    model_ready = (
        model_status == "healthy"
        if settings.app_env == "production"
        else model_status in {"healthy", "research_only"} or not strict_services
    )
    healthy = (
        db_status == "healthy"
        and model_ready
        and (storage_status in {"healthy", "local"} or not strict_services)
    )
    overall = "healthy" if healthy else "unhealthy"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": overall,
        "version": __version__,
        "services": {
            "database": db_status,
            "response_model": model_status,
            "object_storage": storage_status,
        },
    }


@router.get("/health", response_model=HealthResponse)
def health_check(response: Response) -> HealthResponse:
    settings = get_settings()
    db_status = _check_database()
    model_status = _check_model()
    storage_status = _check_storage()
    strict_services = settings.app_env in {"staging", "production"}
    model_ready = (
        model_status == "healthy"
        if settings.app_env == "production"
        else model_status in {"healthy", "research_only"} or not strict_services
    )
    healthy = (
        db_status == "healthy"
        and model_ready
        and (storage_status in {"healthy", "local"} or not strict_services)
    )
    overall = "healthy" if healthy else "unhealthy"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status=overall,
        version=__version__,
        services={
            "database": db_status,
            "response_model": model_status,
            "object_storage": storage_status,
        },
    )

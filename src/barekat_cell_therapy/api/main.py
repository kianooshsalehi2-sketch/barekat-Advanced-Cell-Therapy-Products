"""FastAPI application — research-only CAR-T design and simulation API."""

from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis

from barekat_cell_therapy import __version__
from barekat_cell_therapy.api.middleware import (
    AuthRateLimitMiddleware,
    RequestBodyLimitMiddleware,
    SecurityHeadersMiddleware,
)
from barekat_cell_therapy.api.routes import audit, auth, designs, health, ml, patients, therapy
from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.metrics import metrics_payload
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.ml.governance import model_governance
from barekat_cell_therapy.ml.registry import load_registry
from barekat_cell_therapy.services.human_challenge import HumanChallengeStore

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("starting_app", env=settings.app_env, version=__version__)

    # Validate release governance before infrastructure checks so a clinically
    # blocked model cannot be hidden behind unrelated dependency failures.
    if settings.app_env in {"staging", "production"}:
        from barekat_cell_therapy.ml.predictor import load_response_model

        bundle = load_response_model()
        if bundle is None:
            raise RuntimeError(
                "A trained response model artifact is required in staging/production"
            )
        actual_version = bundle.get("metrics", {}).get("model_version")
        expected_version = Path(settings.response_model).stem.rsplit("_", 1)[-1]
        if actual_version != expected_version:
            raise RuntimeError(
                f"Model artifact version mismatch: expected {expected_version}, "
                f"found {actual_version}"
            )
        if settings.app_env == "production":
            release = model_governance(load_registry(), version=actual_version)
            if not release["clinical_use_allowed"]:
                raise RuntimeError(
                    "Production startup blocked: no model has passed independent biological, "
                    "clinical and governance release gates."
                )
        else:
            logger.warning(
                "research_only_model_loaded",
                model_version=actual_version,
                clinical_use_allowed=False,
            )

    # Validate encryption/key custody after the model release gate. In production,
    # an unvalidated model remains the primary startup blocker and is never masked
    # by an unrelated KMS configuration error.
    if settings.app_env in {"staging", "production"}:
        from barekat_cell_therapy.core.encryption import validate_encryption_configuration

        validate_encryption_configuration()
        logger.info("phi_encryption_provider_validated", provider=settings.phi_encryption_provider)

    rate_limit_redis = None
    if settings.app_env in {"staging", "production"}:
        rate_limit_redis = Redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        try:
            await rate_limit_redis.ping()
        except Exception as exc:
            await rate_limit_redis.aclose()
            raise RuntimeError(
                "Redis is required for shared request-rate protection in staging/production"
            ) from exc

    app.state.auth_rate_limit_redis = rate_limit_redis
    app.state.human_challenge_store = HumanChallengeStore(
        secret_key=settings.secret_key,
        redis_client=rate_limit_redis,
        require_redis=settings.app_env in {"staging", "production"},
    )
    try:
        yield
    finally:
        if rate_limit_redis is not None:
            await rate_limit_redis.aclose()
        logger.info("shutting_down_app")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="CellForge Research Platform",
        description=(
            "Research-only CAR-T design and simulation platform. Model outputs are not "
            "clinically validated and must not be used for treatment decisions."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
        openapi_url="/openapi.json" if settings.debug else None,
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return field-level validation details without reflecting submitted PHI."""
        safe_errors = [
            {
                "loc": [str(part) for part in error.get("loc", ())],
                # Never echo Pydantic's dynamic message/context; validators may include input values.
                "msg": "Invalid value",
                "type": str(error.get("type", "value_error")),
            }
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": safe_errors})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        """Log technical context server-side; never expose exception details to API callers."""
        # Avoid serializing exception text and traceback locals into application logs.
        logger.error(
            "unhandled_api_exception",
            route=getattr(request.scope.get("route"), "path", "unmatched"),
            method=request.method,
            error_type=type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    app.add_middleware(AuthRateLimitMiddleware)
    app.add_middleware(RequestBodyLimitMiddleware, max_body_bytes=1_048_576)
    app.add_middleware(SecurityHeadersMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.debug else [],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = settings.api_prefix
    app.include_router(health.router, prefix=prefix, tags=["Health"])
    app.include_router(auth.router, prefix=prefix, tags=["Auth"])
    app.include_router(patients.router, prefix=prefix, tags=["Patients"])
    app.include_router(designs.router, prefix=prefix, tags=["CAR Designs"])
    app.include_router(therapy.router, prefix=prefix, tags=["Therapy"])
    app.include_router(ml.router, prefix=prefix, tags=["ML"])
    app.include_router(audit.router, prefix=prefix, tags=["Audit"])

    if settings.metrics_enabled:

        @app.get("/metrics", include_in_schema=False)
        def prometheus_metrics(_: object = Depends(require_role("scientist"))) -> Response:
            payload, content_type = metrics_payload()
            return Response(content=payload, media_type=content_type)

    static_dir = Path(__file__).resolve().parents[3] / "static"
    if static_dir.exists():
        app.mount(
            "/dashboard",
            StaticFiles(directory=str(static_dir), html=True),
            name="dashboard",
        )

    return app


app = create_app()

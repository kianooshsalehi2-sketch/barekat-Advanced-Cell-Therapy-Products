"""FastAPI application — CellForge secure API."""

from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import Depends, FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from barekat_cell_therapy import __version__
from barekat_cell_therapy.api.routes import audit, auth, designs, health, ml, patients, therapy
from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.metrics import metrics_payload
from barekat_cell_therapy.core.rbac import require_role

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("starting_app", env=settings.app_env, version=__version__)
    yield
    logger.info("shutting_down_app")


def create_app() -> FastAPI:
    settings = get_settings()
    debug_routes = settings.debug

    app = FastAPI(
        title="CellForge",
        description="Platform for designing and simulating personalized cell therapies (CAR-T)",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if debug_routes else None,
        redoc_url="/redoc" if debug_routes else None,
        openapi_url="/openapi.json" if debug_routes else None,
    )

    cors_origins = settings.allowed_cors_origins
    if settings.debug and not cors_origins:
        cors_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
            max_age=600,
        )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
            "frame-ancestors 'none'"
        )
        if request.url.path.startswith(settings.api_prefix) or request.url.path.startswith("/dashboard"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
        if settings.app_env == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    prefix = settings.api_prefix
    app.include_router(health.router, prefix=prefix, tags=["Health"])
    app.include_router(auth.router, prefix=prefix, tags=["Auth"])
    app.include_router(patients.router, prefix=prefix, tags=["Patients"])
    app.include_router(designs.router, prefix=prefix, tags=["CAR Designs"])
    app.include_router(therapy.router, prefix=prefix, tags=["Therapy"])
    app.include_router(ml.router, prefix=prefix, tags=["ML"])
    app.include_router(audit.router, prefix=prefix, tags=["Audit"])

    if settings.metrics_enabled:

        @app.get(
            "/metrics",
            include_in_schema=False,
            dependencies=[Depends(require_role("scientist"))],
        )
        def prometheus_metrics() -> Response:
            payload, content_type = metrics_payload()
            return Response(content=payload, media_type=content_type)

    static_dir = Path(__file__).resolve().parents[3] / "static"
    if static_dir.exists():
        app.mount("/dashboard", StaticFiles(directory=str(static_dir), html=True), name="dashboard")

    return app


app = create_app()

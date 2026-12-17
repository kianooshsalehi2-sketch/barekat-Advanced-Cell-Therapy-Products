"""Central settings of the cell therapy platform."""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Code capability is implemented, but staging/production still require the verified migration state,
# managed key ring, KMS-backed object storage and TLS guards below.
PHI_ENCRYPTION_IMPLEMENTED = True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        protected_namespaces=("settings_",),
    )

    # Application
    app_name: str = "CellForge"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+psycopg2://barekat:barekat@localhost:5432/barekat_cell_therapy"

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Object Storage
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "barekat"
    s3_secret_key: str = "barekatsecret"
    s3_bucket: str = "barekat-cell-therapy"
    s3_region: str = "us-east-1"
    s3_sse_kms_key_id: str | None = None
    # "s3" tries MinIO/S3 and falls back to local disk; "local" never touches the network
    storage_backend: Literal["s3", "local"] = "s3"
    local_storage_dir: str = "data/uploads"

    # Pipeline
    pipeline_mode: Literal["simulated", "production"] = "simulated"
    pipeline_work_dir: str = "/data/processed"

    # CAR Design
    default_car_version: str = "CARv3"
    supported_targets: str = "CD19,CD20,BCMA,HER2,EGFR,PD-L1,MUC1,CEA"
    min_antigen_expression: float = 10.0

    # Simulation
    simulation_horizon_days: int = 90
    crs_risk_threshold: float = 0.7
    neurotoxicity_risk_threshold: float = 0.3

    # Privacy & Compliance
    phi_encryption_enabled: bool = False
    phi_keyring_json: str | None = None  # Development/tests only; never use for production keys.
    phi_secrets_manager_secret_id: str | None = None
    audit_log_enabled: bool = True

    # Auth
    secret_key: str = "barekat-cell-therapy-dev-secret-change-me"
    access_token_expire_minutes: int = 480
    auth_required: bool = False
    # One-time first-admin bootstrap secret; never use a public/default value.
    bootstrap_admin_token: str | None = None

    # Browser origins allowed only in development mode.
    cors_allowed_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    # ML Models
    model_path: str = "data/models"
    response_model: str = "response_predictor_v1.pkl"

    # Observability
    metrics_enabled: bool = True
    log_json: bool = False
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        """Refuse to boot a production deployment with development security defaults."""
        if self.app_env in {"staging", "production"}:
            if "change-me" in self.secret_key or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be a strong non-default value outside development")
            if not self.auth_required:
                raise ValueError("AUTH_REQUIRED must be true outside development")
            if self.debug:
                raise ValueError("DEBUG must be false outside development")
            if not self.audit_log_enabled:
                raise ValueError("AUDIT_LOG_ENABLED must be true outside development")
            if self.storage_backend != "s3":
                raise ValueError("STORAGE_BACKEND must be s3 outside development")
            if not self.redis_url.startswith("rediss://"):
                raise ValueError("REDIS_URL must use TLS (rediss://) outside development")
            if not self.celery_broker_url.startswith("rediss://") or not self.celery_result_backend.startswith("rediss://"):
                raise ValueError("Celery broker/result URLs must use TLS (rediss://) outside development")
            if not self.s3_endpoint.startswith("https://"):
                raise ValueError("S3_ENDPOINT must use HTTPS outside development")
            default_access_key = type(self).model_fields["s3_access_key"].default
            default_secret_key = type(self).model_fields["s3_secret_key"].default
            if self.s3_access_key == default_access_key or self.s3_secret_key == default_secret_key:
                raise ValueError("S3 credentials must be changed from development defaults")
        if self.app_env in {"staging", "production"}:
            if not PHI_ENCRYPTION_IMPLEMENTED or not self.phi_encryption_enabled:
                raise ValueError(
                    "Non-development deployment is blocked: application-layer PHI encryption is disabled"
                )
            if not self.phi_secrets_manager_secret_id:
                raise ValueError("PHI_SECRETS_MANAGER_SECRET_ID is required outside development")
            if self.phi_keyring_json:
                raise ValueError("PHI_KEYRING_JSON must not be used outside development")
            if not self.s3_sse_kms_key_id:
                raise ValueError("S3_SSE_KMS_KEY_ID is required outside development")
        return self

    @property
    def allowed_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @property
    def target_antigens(self) -> list[str]:
        return [t.strip() for t in self.supported_targets.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

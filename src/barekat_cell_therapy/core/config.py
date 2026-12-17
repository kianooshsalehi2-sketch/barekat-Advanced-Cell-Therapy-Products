"""Central settings of the cell therapy platform."""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        protected_namespaces=("settings_",),
    )

    # Application
    app_name: str = "barekat-cell-therapy"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Database
    database_url: str = "sqlite:///./cellforge_dev.db"

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Object Storage
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "barekat-cell-therapy"
    s3_region: str = "us-east-1"
    # "s3" tries MinIO/S3 and falls back to local disk; "local" never touches the network
    storage_backend: Literal["s3", "local"] = "local"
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
    phi_kms_key_id: str = ""
    phi_kms_region: str = ""
    audit_log_enabled: bool = True

    # Auth — fail closed. Configure a unique key before starting the API.
    secret_key: str = ""
    access_token_expire_minutes: int = 480
    auth_required: bool = True
    bootstrap_admin_token: str = ""
    registration_enabled: bool = False

    # ML dataset access is confined to this root; limits reduce resource-exhaustion risk.
    dataset_dir: str = "data"
    max_dataset_bytes: int = 50_000_000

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
        if self.auth_required:
            lowered = self.secret_key.lower()
            if (
                len(self.secret_key) < 32
                or any(marker in lowered for marker in ("change-me", "replace", "placeholder", "example"))
            ):
                raise ValueError("AUTH_REQUIRED needs a unique SECRET_KEY of at least 32 characters")
        if self.bootstrap_admin_token and len(self.bootstrap_admin_token) < 32:
            raise ValueError("BOOTSTRAP_ADMIN_TOKEN must be at least 32 characters")
        if self.max_dataset_bytes < 1:
            raise ValueError("MAX_DATASET_BYTES must be positive")
        if self.storage_backend == "s3":
            if not self.s3_access_key or not self.s3_secret_key:
                raise ValueError("S3 storage requires explicit S3_ACCESS_KEY and S3_SECRET_KEY")
            if self.s3_access_key.lower() in {"barekat", "minioadmin", "change_me"}:
                raise ValueError("S3_ACCESS_KEY must not use a known example credential")
            if self.s3_secret_key.lower() in {"barekatsecret", "minioadmin", "change_me"}:
                raise ValueError("S3_SECRET_KEY must not use a known example credential")
        if self.app_env == "production":
            if self.debug:
                raise ValueError("DEBUG must be false in production")
            if not self.auth_required:
                raise ValueError("AUTH_REQUIRED must be true in production")
            if not self.phi_encryption_enabled:
                raise ValueError("Production startup blocked: PHI encryption must be enabled")
            if not self.phi_kms_key_id or not self.phi_kms_region:
                raise ValueError("Production startup blocked: PHI encryption KMS key ID and region are required")
        return self

    @property
    def target_antigens(self) -> list[str]:
        return [t.strip() for t in self.supported_targets.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

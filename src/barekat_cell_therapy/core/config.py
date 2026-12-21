"""Central settings of the cell therapy platform."""

import base64
import binascii
import json
import re
from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        protected_namespaces=("settings_",),
    )

    app_name: str = "CellForge"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg2://barekat:barekat@localhost:5432/barekat_cell_therapy"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "barekat-cell-therapy"
    s3_region: str = "us-east-1"
    storage_backend: Literal["s3", "local"] = "s3"
    local_storage_dir: str = "data/uploads"
    # Stable independent HMAC key used to derive opaque object-store names.
    storage_key_hmac_secret: str = "cellforge-development-storage-hmac-secret-change-me"
    # Separate HMAC key prevents raw patient/design identifiers from appearing in audit rows.
    audit_hmac_secret: str = "cellforge-development-audit-hmac-secret-change-me"

    pipeline_mode: Literal["simulated", "production"] = "simulated"
    pipeline_work_dir: str = "/data/processed"

    # CAR Design and Simulation defaults retained from the original application settings.
    default_car_version: str = "CARv3"
    supported_targets: str = "CD19,CD20,BCMA,HER2,EGFR,PD-L1,MUC1,CEA"
    min_antigen_expression: float = 10.0
    simulation_horizon_days: int = 90
    crs_risk_threshold: float = 0.7
    neurotoxicity_risk_threshold: float = 0.3

    # JSON keyring: {"key-id": "base64-encoded-32-byte-key", ...}
    # Keep previous key IDs during rotation until all records and objects are re-encrypted.
    phi_encryption_enabled: bool = False
    phi_key_provider: Literal["local", "aws-kms"] = "local"
    phi_encryption_keys: str = "{}"
    phi_encryption_active_key_id: str = "v1"
    # Temporary, read-only keyring used only during local-to-KMS data migration.
    phi_legacy_local_keys: str = "{}"
    phi_legacy_local_active_key_id: str = "v1"
    phi_kms_key_id: str = ""
    phi_kms_region: str = ""
    audit_log_enabled: bool = True

    secret_key: str = "cellforge-development-secret-change-me"
    access_token_expire_minutes: int = 30
    auth_required: bool = True
    allow_self_registration: bool = False
    rate_limit_enabled: bool = True
    cors_allowed_origins: str = ""

    model_path: str = "data/models"
    response_model: str = "response_predictor_v1.pkl"

    metrics_enabled: bool = True
    log_json: bool = False
    log_level: str = "INFO"

    @staticmethod
    def decode_phi_keyring(raw: str, active_key_id: str) -> dict[str, bytes]:
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("PHI_ENCRYPTION_KEYS must be a JSON object") from exc
        if not isinstance(parsed, dict) or not parsed or active_key_id not in parsed:
            raise ValueError("PHI_ENCRYPTION_ACTIVE_KEY_ID must exist in PHI_ENCRYPTION_KEYS")

        keys: dict[str, bytes] = {}
        for key_id, encoded in parsed.items():
            if not isinstance(key_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", key_id):
                raise ValueError("PHI encryption key IDs must be 1-64 safe ASCII characters")
            if not isinstance(encoded, str):
                raise ValueError(f"PHI encryption key {key_id!r} must be base64 text")
            try:
                decoded = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise ValueError(f"PHI encryption key {key_id!r} is not valid base64") from exc
            if len(decoded) != 32:
                raise ValueError(f"PHI encryption key {key_id!r} must decode to exactly 32 bytes")
            keys[key_id] = decoded
        return keys

    @model_validator(mode="after")
    def _deployment_security_guards(self) -> "Settings":
        if self.app_env in {"staging", "production"}:
            if "change-me" in self.secret_key.lower() or len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY must be a strong non-default value in staging/production")
            if not self.auth_required:
                raise ValueError("AUTH_REQUIRED must be true in staging/production")
            if self.allow_self_registration:
                raise ValueError("ALLOW_SELF_REGISTRATION must be false in staging/production")
            if not self.phi_encryption_enabled:
                raise ValueError("PHI_ENCRYPTION_ENABLED must be true in staging/production")
            if not self.rate_limit_enabled:
                raise ValueError("RATE_LIMIT_ENABLED must be true in staging/production")
            if self.app_env == "production":
                if self.phi_key_provider != "aws-kms":
                    raise ValueError("Production requires PHI_KEY_PROVIDER=aws-kms")
                if not self.phi_kms_key_id or not self.phi_kms_region:
                    raise ValueError("Production requires PHI_KMS_KEY_ID and PHI_KMS_REGION")
                if self.phi_encryption_keys != "{}":
                    raise ValueError("Production must not load active local PHI keys from application configuration")
                if parse_qs(urlsplit(self.database_url).query).get("sslmode") != ["verify-full"]:
                    raise ValueError("Production DATABASE_URL requires sslmode=verify-full")
                if urlsplit(self.redis_url).scheme != "rediss":
                    raise ValueError("Production REDIS_URL must use TLS (rediss://)")
                if urlsplit(self.celery_broker_url).scheme != "rediss":
                    raise ValueError("Production CELERY_BROKER_URL must use TLS (rediss://)")
                if urlsplit(self.celery_result_backend).scheme != "rediss":
                    raise ValueError("Production CELERY_RESULT_BACKEND must use TLS (rediss://)")
                if urlsplit(self.s3_endpoint).scheme != "https":
                    raise ValueError("Production S3_ENDPOINT must use HTTPS")
                if self.access_token_expire_minutes > 60:
                    raise ValueError("Production access tokens must expire within 60 minutes")
            weak_markers = ("change-me", "change-this", "development", "dev-only", "local-only")
            storage_hmac = self.storage_key_hmac_secret.lower()
            if len(self.storage_key_hmac_secret) < 32 or any(
                marker in storage_hmac for marker in weak_markers
            ):
                raise ValueError("STORAGE_KEY_HMAC_SECRET must be a strong independent secret")
            audit_hmac = self.audit_hmac_secret.lower()
            if len(self.audit_hmac_secret) < 32 or any(
                marker in audit_hmac for marker in weak_markers
            ):
                raise ValueError("AUDIT_HMAC_SECRET must be a strong independent secret")
            db_url = urlsplit(self.database_url)
            db_password = (db_url.password or "").lower()
            if not db_url.username or len(db_password) < 32:
                raise ValueError("DATABASE_URL must contain a strong non-default password")
            if any(marker in db_password for marker in weak_markers):
                raise ValueError("DATABASE_URL contains a development/example password")

            redis_url = urlsplit(self.redis_url)
            redis_password = (redis_url.password or "").lower()
            if len(redis_password) < 32:
                raise ValueError("REDIS_URL must contain a strong password")
            if any(marker in redis_password for marker in weak_markers):
                raise ValueError("REDIS_URL contains a development/example password")

            s3_access_key = self.s3_access_key.lower()
            s3_secret_key = self.s3_secret_key.lower()
            if bool(s3_access_key) != bool(s3_secret_key):
                raise ValueError("S3_ACCESS_KEY and S3_SECRET_KEY must be supplied together")
            if s3_access_key:
                if len(s3_access_key) < 16 or len(s3_secret_key) < 32:
                    raise ValueError("Static S3 credentials must be strong deployment secrets")
                if any(marker in s3_access_key for marker in ("local", "development", "example")):
                    raise ValueError("S3_ACCESS_KEY contains a development/example credential")
                if any(marker in s3_secret_key for marker in weak_markers):
                    raise ValueError("S3_SECRET_KEY contains a development/example credential")
            # Empty S3 credentials intentionally select the AWS SDK default credential chain
            # (for example, an EC2/ECS/EKS workload identity or IAM role).
            sensitive_secrets = {
                self.secret_key,
                db_password,
                redis_password,
                self.s3_secret_key,
            }
            if self.storage_key_hmac_secret in sensitive_secrets:
                raise ValueError("STORAGE_KEY_HMAC_SECRET must be distinct from other application secrets")
            if self.storage_key_hmac_secret in {self.s3_access_key, self.s3_secret_key}:
                raise ValueError("STORAGE_KEY_HMAC_SECRET must be distinct from S3 credentials")
            if self.audit_hmac_secret in sensitive_secrets | {self.storage_key_hmac_secret, self.s3_access_key}:
                raise ValueError("AUDIT_HMAC_SECRET must be distinct from all other application secrets")
        if self.phi_encryption_enabled:
            if self.phi_key_provider == "local":
                self.decode_phi_keyring(self.phi_encryption_keys, self.phi_encryption_active_key_id)
            elif not self.phi_kms_key_id or not self.phi_kms_region:
                raise ValueError("AWS KMS provider requires PHI_KMS_KEY_ID and PHI_KMS_REGION")
        if self.phi_legacy_local_keys != "{}":
            self.decode_phi_keyring(
                self.phi_legacy_local_keys, self.phi_legacy_local_active_key_id
            )
        if not 5 <= self.access_token_expire_minutes <= 1440:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be between 5 and 1440")
        return self

    @property
    def allowed_cors_origins(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @property
    def target_antigens(self) -> list[str]:
        return [t.strip() for t in self.supported_targets.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

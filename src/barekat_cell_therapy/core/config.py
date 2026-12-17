"""Central settings of the cell therapy platform."""

import base64
import ipaddress
import json
import math
import re
import secrets
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _has_secret_entropy(value: str, minimum_length: int = 32) -> bool:
    """Reject short, low-diversity and trivially repeated deployment secrets."""
    if not isinstance(value, str) or len(value) < minimum_length or len(set(value)) < 12:
        return False
    # Reject exact repetition of a short pattern such as abcabc or one repeated character.
    for width in range(1, len(value) // 2 + 1):
        if len(value) % width == 0 and value == value[:width] * (len(value) // width):
            return False
    frequencies = [value.count(char) / len(value) for char in set(value)]
    entropy = -sum(freq * math.log2(freq) for freq in frequencies)
    return entropy >= 3.5


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        protected_namespaces=("settings_",),
    )

    # Application
    app_name: str = "barekat-cell-therapy"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+psycopg2://barekat:barekat@localhost:5432/barekat_cell_therapy"
    migration_database_url: str = ""
    app_database_role: str = ""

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
    # Development may fall back to local disk when S3 is unavailable; staging/production fail closed. "local" never touches the network.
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
    phi_encryption_active_key_id: str = ""
    phi_encryption_keys_json: str = ""
    phi_encryption_key_provider: Literal["env", "aws_kms"] = "env"
    phi_encryption_kms_key_id: str = ""
    aws_region: str = ""
    audit_log_enabled: bool = True

    # Auth
    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    bootstrap_admin_token: str = ""
    access_token_expire_minutes: int = 60
    auth_required: bool = True
    trusted_proxy_ips: str = ""

    # ML Models
    model_path: str = "data/models"
    response_model: str = "response_predictor_v2.pkl"
    # Deployment-controlled pin supplied through protected release configuration.
    model_artifact_sha256: str = ""

    # Observability
    metrics_enabled: bool = True
    log_json: bool = False
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _deployment_security_guards(self) -> "Settings":
        """Fail closed when staging or production use development security defaults."""
        if self.app_env in {"staging", "production"}:
            if "secret_key" not in self.model_fields_set:
                raise ValueError(
                    "SECRET_KEY must be explicitly configured from a protected secret source "
                    "in staging and production"
                )
            if "change-me" in self.secret_key or not _has_secret_entropy(self.secret_key):
                raise ValueError(
                    "SECRET_KEY must be a high-entropy non-default value of at least 32 characters"
                )
            if not self.auth_required:
                raise ValueError("AUTH_REQUIRED must be true in staging and production")
            try:
                for network in self.trusted_proxy_ips.split(","):
                    if network.strip():
                        ipaddress.ip_network(network.strip(), strict=False)
            except ValueError as exc:
                raise ValueError("TRUSTED_PROXY_IPS must contain valid IPs or CIDR networks") from exc
            if self.debug:
                raise ValueError("DEBUG must be false in staging and production")
            if not _has_secret_entropy(self.bootstrap_admin_token):
                raise ValueError(
                    "BOOTSTRAP_ADMIN_TOKEN must be a high-entropy value of at least 32 characters"
                )
            if not self.audit_log_enabled:
                raise ValueError("AUDIT_LOG_ENABLED must be true in staging and production")
            if not self.phi_encryption_enabled:
                raise ValueError("PHI_ENCRYPTION_ENABLED must be true in staging and production")
            try:
                keyring = json.loads(self.phi_encryption_keys_json or "{}")
            except (TypeError, ValueError) as exc:
                raise ValueError("PHI_ENCRYPTION_KEYS_JSON must be valid JSON") from exc
            if not isinstance(keyring, dict) or not keyring:
                raise ValueError("PHI_ENCRYPTION_KEYS_JSON must contain at least one key")
            if self.phi_encryption_active_key_id not in keyring:
                raise ValueError("PHI_ENCRYPTION_ACTIVE_KEY_ID must name a key in the keyring")
            if self.app_env == "production" and self.phi_encryption_key_provider != "aws_kms":
                raise ValueError("Production requires PHI_ENCRYPTION_KEY_PROVIDER=aws_kms")
            if self.phi_encryption_key_provider == "aws_kms" and (
                not self.phi_encryption_kms_key_id.strip() or not self.aws_region.strip()
            ):
                raise ValueError("AWS KMS provider requires PHI_ENCRYPTION_KMS_KEY_ID and AWS_REGION")
            for key_id, encoded_key in keyring.items():
                if not isinstance(key_id, str) or not re.fullmatch("[A-Za-z0-9._-]{1,32}", key_id):
                    raise ValueError("PHI encryption key IDs must be 1-32 safe characters")
                try:
                    decoded_key = base64.b64decode(encoded_key, validate=True)
                except (TypeError, ValueError) as exc:
                    raise ValueError("PHI encryption keys must be valid Base64") from exc
                if self.phi_encryption_key_provider == "aws_kms":
                    if len(decoded_key) < 32:
                        raise ValueError("KMS encrypted PHI data key is too short")
                elif len(decoded_key) != 32:
                    raise ValueError("Every plaintext PHI encryption key must decode to exactly 32 bytes")
            if not 1 <= self.access_token_expire_minutes <= 60:
                raise ValueError(
                    "ACCESS_TOKEN_EXPIRE_MINUTES must be between 1 and 60 in staging/production"
                )
            if self.storage_backend != "s3":
                raise ValueError(
                    "STORAGE_BACKEND must use managed S3-compatible storage in staging/production"
                )
            if self.app_env == "production":
                s3_parts = urlsplit(self.s3_endpoint)
                s3_host = (s3_parts.hostname or "").lower()
                if (
                    s3_parts.scheme.lower() != "https"
                    or not s3_host
                    or s3_host in {"localhost", "127.0.0.1", "::1"}
                ):
                    raise ValueError(
                        "S3_ENDPOINT must use a remote HTTPS endpoint in production"
                    )
            if (
                not self.s3_access_key
                or self.s3_access_key.strip().lower() in {"barekat", "minioadmin"}
                or not _has_secret_entropy(self.s3_secret_key)
                or self.s3_secret_key.strip().lower() in {"barekatsecret", "minioadmin"}
            ):
                raise ValueError(
                    "S3_ACCESS_KEY and S3_SECRET_KEY must be non-default credentials "
                    "in staging and production"
                )
            try:
                database_url = make_url(self.database_url)
            except Exception as exc:
                raise ValueError("DATABASE_URL must be a valid authenticated database URL") from exc
            database_password = database_url.password or ""
            if self.app_env == "production":
                if database_url.get_backend_name() != "postgresql":
                    raise ValueError("Production requires PostgreSQL for audit append-only controls")
                if (
                    not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", self.app_database_role)
                    or database_url.username != self.app_database_role
                ):
                    raise ValueError(
                        "APP_DATABASE_ROLE must be a safe identifier matching DATABASE_URL username"
                    )
                try:
                    migration_url = make_url(self.migration_database_url)
                except Exception as exc:
                    raise ValueError(
                        "MIGRATION_DATABASE_URL must be a valid privileged migration URL"
                    ) from exc
                if (
                    migration_url.get_backend_name() != "postgresql"
                    or not migration_url.host
                    or migration_url.host in {"localhost", "127.0.0.1", "::1"}
                    or migration_url.host != database_url.host
                    or migration_url.database != database_url.database
                    or not migration_url.username
                    or migration_url.username == self.app_database_role
                    or not _has_secret_entropy(migration_url.password or "")
                    or migration_url.query.get("sslmode") != "verify-full"
                ):
                    raise ValueError(
                        "MIGRATION_DATABASE_URL must use a separate privileged identity and verified TLS"
                    )
            if (
                self.app_env == "production"
                and database_url.query.get("sslmode") != "verify-full"
            ):
                raise ValueError(
                    "DATABASE_URL must use sslmode=verify-full in production"
                )
            if (
                not database_url.host
                or database_url.host in {"localhost", "127.0.0.1", "::1"}
                or not database_url.username
                or database_url.username in {"barekat", "postgres", "root"}
                or not database_url.database
                or not _has_secret_entropy(database_password)
                or database_password.strip().lower() in {"password", "changeme", "barekat"}
            ):
                raise ValueError(
                    "DATABASE_URL must use remote, non-default credentials with a 32+ character password"
                )
            for setting_name, redis_url in (
                ("REDIS_URL", self.redis_url),
                ("CELERY_BROKER_URL", self.celery_broker_url),
                ("CELERY_RESULT_BACKEND", self.celery_result_backend),
            ):
                try:
                    parsed_redis_url = urlsplit(redis_url)
                    redis_password = parsed_redis_url.password or ""
                    redis_host = parsed_redis_url.hostname
                except ValueError as exc:
                    raise ValueError(
                        f"{setting_name} must be a valid authenticated Redis URL"
                    ) from exc
                if (
                    self.app_env == "production"
                    and parsed_redis_url.scheme != "rediss"
                ):
                    raise ValueError(f"{setting_name} must use rediss:// TLS in production")
                if (
                    parsed_redis_url.scheme not in {"redis", "rediss"}
                    or not redis_host
                    or redis_host.lower() in {"localhost", "127.0.0.1", "::1"}
                    or not _has_secret_entropy(redis_password)
                ):
                    raise ValueError(
                        f"{setting_name} must use a remote Redis host and a high-entropy "
                        "password of at least 32 characters in staging/production"
                    )
        return self

    @property
    def target_antigens(self) -> list[str]:
        return [t.strip() for t in self.supported_targets.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

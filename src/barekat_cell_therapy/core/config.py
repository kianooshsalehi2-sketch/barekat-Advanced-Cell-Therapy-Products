"""Central settings of the cell therapy platform."""

import base64
import ipaddress
import json
import math
import os
import re
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from pydantic import model_validator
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
        extra="ignore",  # Compose .env files also contain POSTGRES_* / MINIO_ROOT_* variables.
        protected_namespaces=("settings_",),
    )

    # Application
    app_name: str = "barekat-cell-therapy"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    data_root: str = "data"

    # Database
    database_url: str = "postgresql+psycopg2://barekat:barekat@localhost:5432/barekat_cell_therapy"

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # Object Storage
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    # Production must use the workload's short-lived cloud identity, never static S3 keys.
    s3_use_iam_role: bool = False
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
    phi_encryption_provider: Literal["static", "aws_kms"] = "static"
    phi_encryption_active_key_id: str = ""
    phi_encryption_keys_json: str = ""
    # Decryption-only keyring for legacy cfenc:v1 values during KMS migration.
    phi_encryption_legacy_keys_json: str = ""
    phi_encryption_migration_complete: bool = False
    phi_kms_key_id: str = ""
    phi_kms_region: str = ""
    audit_log_enabled: bool = True
    # Production audit exports are written to a separately administered S3 Object Lock bucket.
    audit_worm_enabled: bool = False
    audit_worm_bucket: str = ""
    audit_worm_region: str = ""
    audit_worm_kms_key_id: str = ""
    audit_worm_hmac_key: str = ""
    audit_worm_retention_days: int = 3650

    # Auth
    secret_key: str = "barekat-cell-therapy-dev-secret-change-me"
    bootstrap_admin_token: str = ""
    registration_enabled: bool = False
    access_token_expire_minutes: int = 60
    auth_required: bool = False
    trusted_proxy_ips: str = ""

    # ML Models
    model_path: str = "data/models"
    response_model: str = "response_predictor_v2.pkl"

    # Observability
    metrics_enabled: bool = True
    log_json: bool = False
    log_level: str = "INFO"

    @model_validator(mode="after")
    def _deployment_security_guards(self) -> "Settings":
        """Fail closed when staging or production use development security defaults."""
        if self.app_env in {"staging", "production"}:
            if "change-me" in self.secret_key or not _has_secret_entropy(self.secret_key):
                raise ValueError(
                    "SECRET_KEY must be a high-entropy non-default value of at least 32 characters"
                )
            if not self.auth_required:
                raise ValueError("AUTH_REQUIRED must be true in staging and production")
            if self.registration_enabled:
                raise ValueError(
                    "REGISTRATION_ENABLED must be false in staging/production until verified email registration is implemented"
                )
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
            if self.phi_encryption_provider == "aws_kms":
                key_match = re.fullmatch(
                    r"arn:[A-Za-z0-9-]+:kms:([a-z0-9-]+):[0-9]{12}:key/[A-Za-z0-9-]+",
                    self.phi_kms_key_id,
                )
                if not key_match or key_match.group(1) != self.phi_kms_region:
                    raise ValueError(
                        "PHI_KMS_KEY_ID must be a full KMS key ARN matching PHI_KMS_REGION"
                    )
                if self.phi_encryption_keys_json.strip():
                    raise ValueError(
                        "PHI_ENCRYPTION_KEYS_JSON must be empty when PHI_ENCRYPTION_PROVIDER=aws_kms"
                    )
                legacy_keyring_configured = bool(self.phi_encryption_legacy_keys_json.strip())
                if legacy_keyring_configured == self.phi_encryption_migration_complete:
                    raise ValueError(
                        "Configure PHI_ENCRYPTION_LEGACY_KEYS_JSON while migration is incomplete, "
                        "or set PHI_ENCRYPTION_MIGRATION_COMPLETE=true only after all legacy "
                        "cfenc:v1 records have been rewrapped and verified."
                    )
                if legacy_keyring_configured:
                    try:
                        legacy_keys = json.loads(self.phi_encryption_legacy_keys_json)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(
                            "PHI_ENCRYPTION_LEGACY_KEYS_JSON must be valid JSON"
                        ) from exc
                    if not isinstance(legacy_keys, dict) or not legacy_keys:
                        raise ValueError(
                            "PHI_ENCRYPTION_LEGACY_KEYS_JSON must contain a key map"
                        )
                    for legacy_key_id, encoded_key in legacy_keys.items():
                        if (
                            not isinstance(legacy_key_id, str)
                            or not re.fullmatch("[A-Za-z0-9._-]{1,32}", legacy_key_id)
                        ):
                            raise ValueError("Legacy PHI key IDs must be 1-32 safe characters")
                        try:
                            legacy_key = base64.b64decode(encoded_key, validate=True)
                        except (TypeError, ValueError) as exc:
                            raise ValueError("Legacy PHI keys must be valid Base64") from exc
                        if len(legacy_key) != 32:
                            raise ValueError("Every legacy PHI key must decode to exactly 32 bytes")
            else:
                if self.app_env == "production":
                    raise ValueError(
                        "PHI_ENCRYPTION_PROVIDER must be aws_kms in production; static environment keyrings are not accepted"
                    )
                try:
                    keyring = json.loads(self.phi_encryption_keys_json or "{}")
                except (TypeError, ValueError) as exc:
                    raise ValueError("PHI_ENCRYPTION_KEYS_JSON must be valid JSON") from exc
                if not isinstance(keyring, dict) or not keyring:
                    raise ValueError("PHI_ENCRYPTION_KEYS_JSON must contain at least one key")
                if self.phi_encryption_active_key_id not in keyring:
                    raise ValueError("PHI_ENCRYPTION_ACTIVE_KEY_ID must name a key in the keyring")
                for key_id, encoded_key in keyring.items():
                    if not isinstance(key_id, str) or not re.fullmatch("[A-Za-z0-9._-]{1,32}", key_id):
                        raise ValueError("PHI encryption key IDs must be 1-32 safe characters")
                    try:
                        decoded_key = base64.b64decode(encoded_key, validate=True)
                    except (TypeError, ValueError) as exc:
                        raise ValueError("PHI encryption keys must be valid Base64") from exc
                    if len(decoded_key) != 32:
                        raise ValueError("Every PHI encryption key must decode to exactly 32 bytes")
            if not 1 <= self.access_token_expire_minutes <= 60:
                raise ValueError(
                    "ACCESS_TOKEN_EXPIRE_MINUTES must be between 1 and 60 in staging/production"
                )
            if self.storage_backend != "s3":
                raise ValueError(
                    "STORAGE_BACKEND must use managed S3-compatible storage in staging/production"
                )
            if self.app_env == "production":
                if not self.s3_use_iam_role:
                    raise ValueError("S3_USE_IAM_ROLE must be true in production; static S3 credentials are prohibited")
                if self.s3_access_key or self.s3_secret_key:
                    raise ValueError("S3_ACCESS_KEY and S3_SECRET_KEY must be empty when workload identity is enabled")
                if any(os.environ.get(name) for name in (
                    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"
                )):
                    raise ValueError("Static AWS credential environment variables are prohibited; use workload identity")
            elif (
                not self.s3_access_key
                or self.s3_access_key.strip().lower() in {"barekat", "minioadmin"}
                or not _has_secret_entropy(self.s3_secret_key)
                or self.s3_secret_key.strip().lower() in {"barekatsecret", "minioadmin"}
            ):
                raise ValueError(
                    "S3_ACCESS_KEY and S3_SECRET_KEY must be non-default credentials "
                    "in staging"
                )
            try:
                database_url = make_url(self.database_url)
            except Exception as exc:
                raise ValueError("DATABASE_URL must be a valid authenticated database URL") from exc
            database_password = database_url.password or ""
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
                    parsed_redis_url.scheme not in {"redis", "rediss"}
                    or not redis_host
                    or redis_host.lower() in {"localhost", "127.0.0.1", "::1"}
                    or not _has_secret_entropy(redis_password)
                ):
                    raise ValueError(
                        f"{setting_name} must use a remote Redis host and a high-entropy "
                        "password of at least 32 characters in staging/production"
                    )
                if self.app_env == "production" and parsed_redis_url.scheme != "rediss":
                    raise ValueError(f"{setting_name} must use rediss:// TLS in production")

            if self.app_env == "production":
                if not self.audit_worm_enabled:
                    raise ValueError("AUDIT_WORM_ENABLED must be true in production")
                if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", self.audit_worm_bucket):
                    raise ValueError("AUDIT_WORM_BUCKET must be a valid lowercase S3 bucket name")
                if not re.fullmatch(r"[a-z]{2}(?:-gov)?-[a-z]+-\\d", self.audit_worm_region):
                    raise ValueError("AUDIT_WORM_REGION must be a valid AWS region")
                audit_kms_match = re.fullmatch(
                    r"arn:[A-Za-z0-9-]+:kms:([a-z0-9-]+):[0-9]{12}:key/[A-Za-z0-9-]+",
                    self.audit_worm_kms_key_id,
                )
                if not audit_kms_match or audit_kms_match.group(1) != self.audit_worm_region:
                    raise ValueError("AUDIT_WORM_KMS_KEY_ID must be a full key ARN matching AUDIT_WORM_REGION")
                if not _has_secret_entropy(self.audit_worm_hmac_key):
                    raise ValueError("AUDIT_WORM_HMAC_KEY must be a high-entropy secret of at least 32 characters")
                if not 365 <= self.audit_worm_retention_days <= 36500:
                    raise ValueError("AUDIT_WORM_RETENTION_DAYS must be between 365 and 36500")
                if database_url.query.get("sslmode") != "verify-full":
                    raise ValueError("DATABASE_URL must use sslmode=verify-full in production")
                try:
                    parsed_s3_endpoint = urlsplit(self.s3_endpoint)
                except ValueError as exc:
                    raise ValueError("S3_ENDPOINT must be a valid HTTPS URL in production") from exc
                if parsed_s3_endpoint.scheme != "https" or not parsed_s3_endpoint.hostname:
                    raise ValueError("S3_ENDPOINT must use HTTPS in production")
        return self

    @property
    def target_antigens(self) -> list[str]:
        return [t.strip() for t in self.supported_targets.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

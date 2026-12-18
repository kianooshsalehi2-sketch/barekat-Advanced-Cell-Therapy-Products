"""File storage service on MinIO/S3."""

import io
import json
import re
from pathlib import Path, PurePosixPath

import boto3
from botocore.client import Config

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.encryption import decrypt_text, encrypt_text, is_encrypted


_OBJECT_KEY_PATTERNS = (
    re.compile(r"^profiles/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$"),
    re.compile(r"^car-designs/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$"),
    re.compile(r"^simulations/[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$"),
    re.compile(
        r"^protocols/[A-Za-z0-9][A-Za-z0-9_-]{0,63}/"
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$"
    ),
)


def _validate_object_key(object_key: str) -> str:
    """Restrict object paths to known CellForge namespaces and opaque identifiers."""
    if not isinstance(object_key, str) or not object_key or len(object_key) > 512:
        raise ValueError("Invalid CellForge storage object key")
    if "\\" in object_key or "\x00" in object_key:
        raise ValueError("Invalid CellForge storage object key")
    path = PurePosixPath(object_key)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("Invalid CellForge storage object key")
    if not any(pattern.fullmatch(object_key) for pattern in _OBJECT_KEY_PATTERNS):
        raise ValueError("Storage object key is outside approved CellForge namespaces")
    return object_key


class StorageService:
    """Manage genomic profiles, CAR designs and production protocols."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self.local_only = settings.storage_backend == "local"
        self.strict_storage = settings.app_env in {"staging", "production"} and not self.local_only
        self.local_dir = Path(settings.local_storage_dir)
        client_kwargs = {
            "endpoint_url": settings.s3_endpoint,
            "region_name": settings.s3_region,
            "config": Config(
                signature_version="s3v4",
                connect_timeout=3,
                read_timeout=10,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        }
        if not getattr(settings, "s3_use_iam_role", False):
            client_kwargs["aws_access_key_id"] = settings.s3_access_key
            client_kwargs["aws_secret_access_key"] = settings.s3_secret_key
        self.client = None if self.local_only else boto3.client("s3", **client_kwargs)

    def ensure_bucket(self) -> None:
        if self.client is None:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:
            # Staging/production identities must not need s3:CreateBucket. Buckets
            # are provisioned by infrastructure automation; missing/inaccessible
            # buckets fail closed instead of silently broadening IAM permissions.
            if self.strict_storage:
                raise
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except Exception:
                raise

    def upload_bytes(
        self,
        data: bytes,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        object_key = _validate_object_key(object_key)
        if self.local_only:
            return self._write_local(data, object_key)
        try:
            self.ensure_bucket()
            self.client.upload_fileobj(
                io.BytesIO(data),
                self.bucket,
                object_key,
                ExtraArgs={"ContentType": content_type},
            )
            return f"s3://{self.bucket}/{object_key}"
        except Exception:
            if self.strict_storage:
                raise
            return self._write_local(data, object_key)

    def _local_path(self, object_key: str) -> Path:
        """Resolve local objects without following symlinks outside the storage root."""
        root = self.local_dir.resolve()
        candidate = root / object_key
        resolved_parent = candidate.parent.resolve()
        try:
            resolved_parent.relative_to(root)
        except ValueError as exc:
            raise ValueError("Local storage object path escapes the configured root") from exc
        if candidate.is_symlink():
            raise ValueError("Local storage object path must not be a symlink")
        return resolved_parent / candidate.name

    def _write_local(self, data: bytes, object_key: str) -> str:
        local_path = self._local_path(object_key)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        # Re-check after directory creation in case an existing path component is replaced.
        local_path = self._local_path(object_key)
        local_path.write_bytes(data)
        return str(local_path.resolve())

    def upload_json(self, payload: dict | list, object_key: str) -> str:
        settings = get_settings()
        serialized = json.dumps(payload, ensure_ascii=False)
        if settings.phi_encryption_enabled:
            serialized = encrypt_text(
                serialized, f"s3-json:{self.bucket}:{object_key}"
            )
        return self.upload_bytes(
            serialized.encode("utf-8"),
            object_key,
            content_type="application/octet-stream" if settings.phi_encryption_enabled else "application/json",
        )

    def download_bytes(self, object_key: str) -> bytes:
        object_key = _validate_object_key(object_key)
        if self.local_only:
            return self._local_path(object_key).read_bytes()
        try:
            buffer = io.BytesIO()
            self.client.download_fileobj(self.bucket, object_key, buffer)
            return buffer.getvalue()
        except Exception:
            if self.strict_storage:
                raise
            return self._local_path(object_key).read_bytes()

    def download_json(self, object_key: str) -> dict | list:
        raw = self.download_bytes(object_key).decode("utf-8")
        if is_encrypted(raw):
            raw = decrypt_text(raw, f"s3-json:{self.bucket}:{object_key}")
        elif get_settings().phi_encryption_enabled:
            raise ValueError(
                "Plaintext object found while PHI encryption is enabled; "
                "migrate stored objects before enabling protected access."
            )
        return json.loads(raw)

    def delete_object(self, object_key: str) -> None:
        """Delete a previously written CellForge object during transaction compensation."""
        object_key = _validate_object_key(object_key)
        if self.local_only:
            path = self._local_path(object_key)
            if path.exists():
                path.unlink()
            return
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except Exception:
            if self.strict_storage:
                raise
            # Development may have persisted the object through the local fallback.
        local_path = self._local_path(object_key)
        if local_path.exists():
            local_path.unlink()

    def profile_key(self, patient_id: str) -> str:
        return f"profiles/{patient_id}.json"

    def car_design_key(self, design_id: str) -> str:
        return f"car-designs/{design_id}.json"

    def protocol_key(self, patient_id: str, design_id: str) -> str:
        return f"protocols/{patient_id}/{design_id}.json"

    def simulation_key(self, simulation_id: str) -> str:
        return f"simulations/{simulation_id}.json"


def get_storage() -> StorageService:
    return StorageService()

"""Secure S3/local object storage with path validation and PHI encryption."""

import hashlib
import hmac
import io
import json
from pathlib import Path, PurePosixPath

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.crypto import decrypt_object_bytes, encrypt_object_bytes


class StorageError(RuntimeError):
    """Raised when secure object storage is unavailable or inconsistent."""


def validate_object_key(object_key: str) -> PurePosixPath:
    if not isinstance(object_key, str) or not object_key or "\x00" in object_key:
        raise ValueError("Object key must be a non-empty text path")
    if "\\" in object_key or ":" in object_key:
        raise ValueError("Object key must use POSIX separators and cannot contain a drive prefix")
    path = PurePosixPath(object_key)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError("Object key cannot be absolute or contain traversal segments")
    if not path.parts:
        raise ValueError("Object key cannot be empty")
    return path


class StorageService:
    """Manage genomic profiles, CAR designs, simulations and protocols."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self.local_only = settings.storage_backend == "local"
        self.local_dir = Path(settings.local_storage_dir)
        if not self.local_only:
            if bool(settings.s3_access_key) != bool(settings.s3_secret_key):
                raise StorageError("S3 access and secret credentials must be supplied together")
            client_kwargs = {
                "endpoint_url": settings.s3_endpoint,
                "region_name": settings.s3_region,
                "config": Config(signature_version="s3v4"),
            }
            # With no static keys, boto3 resolves credentials from the runtime IAM role/provider chain.
            if settings.s3_access_key and settings.s3_secret_key:
                client_kwargs["aws_access_key_id"] = settings.s3_access_key
                client_kwargs["aws_secret_access_key"] = settings.s3_secret_key
            self.client = boto3.client("s3", **client_kwargs)
        else:
            self.client = None

    def ensure_bucket(self) -> None:
        if self.client is None:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code not in {"404", "NoSuchBucket", "NotFound"}:
                raise StorageError(f"Unable to verify object-storage bucket: {code}") from exc
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except Exception as create_exc:
                raise StorageError("Object-storage bucket does not exist and could not be created") from create_exc
        except Exception as exc:
            raise StorageError("Object-storage bucket verification failed") from exc

    def _local_path(self, object_key: str) -> Path:
        safe_key = validate_object_key(object_key)
        root = self.local_dir.resolve()
        local_path = root.joinpath(*safe_key.parts).resolve()
        if local_path == root or not local_path.is_relative_to(root):
            raise ValueError("Object key resolves outside the configured local storage directory")
        return local_path

    def _write_local(self, data: bytes, object_key: str) -> str:
        local_path = self._local_path(object_key)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        # Re-resolve after directory creation to catch symlinks created in a missing path.
        local_path = self._local_path(object_key)
        local_path.write_bytes(data)
        return str(local_path)

    def upload_bytes(
        self,
        data: bytes,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        validate_object_key(object_key)
        payload = (
            encrypt_object_bytes(data, object_key)
            if get_settings().phi_encryption_enabled
            else data
        )
        if self.local_only:
            return self._write_local(payload, object_key)

        try:
            self.ensure_bucket()
            self.client.upload_fileobj(
                io.BytesIO(payload),
                self.bucket,
                object_key,
                ExtraArgs={
                    "ContentType": content_type,
                    "Metadata": {
                        "encryption": "AES-256-GCM" if get_settings().phi_encryption_enabled else "disabled"
                    },
                },
            )
        except Exception as exc:
            # Never silently downgrade PHI protection to a local plaintext write.
            raise StorageError("Object upload failed; local fallback is disabled") from exc
        return f"s3://{self.bucket}/{object_key}"

    def upload_json(self, payload: dict | list, object_key: str) -> str:
        return self.upload_bytes(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            object_key,
            content_type="application/json",
        )

    def delete_object(self, object_key: str) -> None:
        """Delete one validated object; never fall back to another storage backend."""
        validate_object_key(object_key)
        if self.local_only:
            try:
                self._local_path(object_key).unlink(missing_ok=True)
            except OSError as exc:
                raise StorageError("Local object cleanup failed") from exc
            return
        try:
            self.client.delete_object(Bucket=self.bucket, Key=object_key)
        except Exception as exc:
            raise StorageError("Object cleanup failed") from exc


    def download_bytes(self, object_key: str) -> bytes:
        validate_object_key(object_key)
        if self.local_only:
            try:
                payload = self._local_path(object_key).read_bytes()
            except OSError as exc:
                raise StorageError("Local object is unavailable") from exc
        else:
            try:
                buffer = io.BytesIO()
                self.client.download_fileobj(self.bucket, object_key, buffer)
                payload = buffer.getvalue()
            except Exception as exc:
                raise StorageError("Object download failed; local fallback is disabled") from exc

        if get_settings().phi_encryption_enabled:
            return decrypt_object_bytes(payload, object_key)
        return payload

    def download_json(self, object_key: str) -> dict | list:
        return json.loads(self.download_bytes(object_key).decode("utf-8"))

    @staticmethod
    def _opaque_identifier(namespace: str, identifier: str) -> str:
        """Derive a stable HMAC-SHA256 object name without exposing the source identifier."""
        secret = get_settings().storage_key_hmac_secret.encode("utf-8")
        if len(secret) < 32:
            raise StorageError("STORAGE_KEY_HMAC_SECRET must contain at least 32 bytes")
        if not identifier:
            raise ValueError("Object identifier must not be empty")
        message = namespace.encode("utf-8") + b":" + identifier.encode("utf-8")
        return hmac.new(secret, message, hashlib.sha256).hexdigest()

    def profile_key(self, patient_id: str, object_version_id: str | None = None) -> str:
        identifier = f"{patient_id}:{object_version_id}" if object_version_id else patient_id
        return f"profiles/{self._opaque_identifier('profile', identifier)}.json"

    def car_design_key(self, design_id: str) -> str:
        return f"car-designs/{self._opaque_identifier('design', design_id)}.json"

    def protocol_key(
        self,
        patient_id: str,
        design_id: str,
        object_version_id: str | None = None,
    ) -> str:
        identifier = f"{patient_id}:{design_id}"
        if object_version_id:
            identifier = f"{identifier}:{object_version_id}"
        return f"protocols/{self._opaque_identifier('protocol', identifier)}.json"

    def simulation_key(self, simulation_id: str) -> str:
        return f"simulations/{self._opaque_identifier('simulation', simulation_id)}.json"


def get_storage() -> StorageService:
    return StorageService()

"""File storage service on MinIO/S3."""

import io
import json
from pathlib import Path

import boto3
from botocore.client import Config

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.phi import blind_index, decrypt_value, encrypt_value


class StorageService:
    """Manage research artifacts and application objects."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self.local_only = settings.storage_backend == "local"
        self.production = settings.app_env in {"staging", "production"}
        self.sse_kms_key_id = settings.s3_sse_kms_key_id
        self.local_dir = Path(settings.local_storage_dir)
        self.client = None if self.local_only else boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(signature_version="s3v4"),
        )

    @staticmethod
    def _validate_object_key(object_key: str) -> str:
        """Reject absolute, traversal, empty, and platform-specific path components."""
        if (
            not isinstance(object_key, str)
            or not object_key
            or "\\" in object_key
            or "\x00" in object_key
            or object_key.startswith("/")
        ):
            raise ValueError("Invalid object key")
        parts = object_key.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ValueError("Invalid object key")
        return object_key

    def _local_path(self, object_key: str) -> Path:
        """Resolve a local key and reject symlink escapes from the storage root."""
        safe_key = self._validate_object_key(object_key)
        root = self.local_dir.resolve()
        target = (root / safe_key).resolve()
        if not target.is_relative_to(root):
            raise ValueError("Object key resolves outside the local storage directory")
        return target

    def ensure_bucket(self) -> None:
        if self.client is None:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:
            # Provisioning belongs to infrastructure automation, never the runtime
            # application role. A target-environment permission/configuration error
            # must fail closed instead of attempting CreateBucket.
            if self.production:
                raise
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except Exception:
                # Development can still fall back to local storage in upload_bytes.
                return

    def upload_bytes(
        self,
        data: bytes,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        object_key = self._validate_object_key(object_key)
        if self.local_only:
            return self._write_local(data, object_key)
        try:
            self.ensure_bucket()
            extra_args = {"ContentType": content_type}
            if self.sse_kms_key_id:
                extra_args["ServerSideEncryption"] = "aws:kms"
                extra_args["SSEKMSKeyId"] = self.sse_kms_key_id
            self.client.upload_fileobj(
                io.BytesIO(data),
                self.bucket,
                object_key,
                ExtraArgs=extra_args,
            )
            return f"s3://{self.bucket}/{object_key}"
        except Exception:
            if self.production:
                raise
            return self._write_local(data, object_key)

    def _write_local(self, data: bytes, object_key: str) -> str:
        local_path = self._local_path(object_key)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(data)
        return str(local_path)

    def upload_json(self, payload: dict | list, object_key: str) -> str:
        return self.upload_bytes(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            object_key,
            content_type="application/json",
        )

    def download_bytes(self, object_key: str) -> bytes:
        object_key = self._validate_object_key(object_key)
        if self.local_only:
            return self._local_path(object_key).read_bytes()
        try:
            buffer = io.BytesIO()
            self.client.download_fileobj(self.bucket, object_key, buffer)
            return buffer.getvalue()
        except Exception:
            if self.production:
                raise
            return self._local_path(object_key).read_bytes()

    def download_json(self, object_key: str) -> dict | list:
        return json.loads(self.download_bytes(object_key).decode("utf-8"))

    def upload_phi_json(self, payload: dict | list, object_key: str) -> str:
        """Store patient-bearing JSON as an authenticated envelope; never plaintext."""
        safe_key = self._validate_object_key(object_key)
        context = f"object:{self.bucket}:{safe_key}"
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        encrypted = encrypt_value(serialized, context).encode("utf-8")
        return self.upload_bytes(
            encrypted, safe_key, content_type="application/vnd.cellforge.phi-envelope"
        )

    def download_phi_json(self, object_key: str) -> dict | list:
        """Decrypt a PHI object using object-key AAD; plaintext fallback is forbidden."""
        safe_key = self._validate_object_key(object_key)
        context = f"object:{self.bucket}:{safe_key}"
        envelope = self.download_bytes(safe_key).decode("utf-8")
        return json.loads(decrypt_value(envelope, context))

    @staticmethod
    def _opaque_component(value: str) -> str:
        """Avoid raw subject identifiers and path traversal in object-key components."""
        return blind_index(value, "storage.patient-object-key")

    def profile_key(self, patient_id: str, project_id: str | None = None) -> str:
        prefix = f"projects/{project_id}/" if project_id else ""
        return f"{prefix}profiles/{self._opaque_component(patient_id)}.json"

    def car_design_key(self, design_id: str, project_id: str | None = None) -> str:
        prefix = f"projects/{project_id}/" if project_id else ""
        return f"{prefix}car-designs/{design_id}.json"

    def protocol_key(
        self, patient_id: str, design_id: str, project_id: str | None = None
    ) -> str:
        prefix = f"projects/{project_id}/" if project_id else ""
        patient_component = self._opaque_component(patient_id)
        return f"{prefix}protocols/{patient_component}/{design_id}.json"

    def simulation_key(self, simulation_id: str, project_id: str | None = None) -> str:
        prefix = f"projects/{project_id}/" if project_id else ""
        return f"{prefix}simulations/{simulation_id}.json"


def get_storage() -> StorageService:
    return StorageService()

"""File storage service on MinIO/S3."""

import hashlib
import io
import json
from pathlib import Path

import boto3
from botocore.client import Config

from barekat_cell_therapy.core.config import get_settings


class StorageService:
    """Manage research artifacts and application objects."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self.local_only = settings.storage_backend == "local"
        self.production = settings.app_env == "production"
        self.local_dir = Path(settings.local_storage_dir)
        self.client = None if self.local_only else boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(signature_version="s3v4"),
        )

    def ensure_bucket(self) -> None:
        if self.client is None:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except Exception:
                if self.production:
                    raise

    def upload_bytes(
        self,
        data: bytes,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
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
            if self.production:
                raise
            return self._write_local(data, object_key)

    def _write_local(self, data: bytes, object_key: str) -> str:
        local_path = self.local_dir / object_key
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(data)
        return str(local_path.resolve())

    def upload_json(self, payload: dict | list, object_key: str) -> str:
        return self.upload_bytes(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            object_key,
            content_type="application/json",
        )

    def download_bytes(self, object_key: str) -> bytes:
        if self.local_only:
            return (self.local_dir / object_key).read_bytes()
        try:
            buffer = io.BytesIO()
            self.client.download_fileobj(self.bucket, object_key, buffer)
            return buffer.getvalue()
        except Exception:
            if self.production:
                raise
            return (self.local_dir / object_key).read_bytes()

    def download_json(self, object_key: str) -> dict | list:
        return json.loads(self.download_bytes(object_key).decode("utf-8"))

    @staticmethod
    def _opaque_component(value: str) -> str:
        """Avoid raw subject identifiers and path traversal in object-key components."""
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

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

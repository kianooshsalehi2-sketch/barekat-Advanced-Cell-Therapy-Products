"""File storage service on MinIO/S3."""

import io
import json
from pathlib import Path, PurePosixPath, PureWindowsPath

import boto3
from botocore.client import Config

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.phi_encryption import ENVELOPE_PREFIX, get_phi_cipher


class StorageService:
    """Manage genomic profiles, CAR designs and production protocols."""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self.local_only = settings.storage_backend == "local"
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
                pass

    def upload_bytes(
        self,
        data: bytes,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        settings = get_settings()
        if settings.phi_encryption_enabled:
            data = get_phi_cipher().encrypt_bytes(data, f"storage:{object_key}").encode("ascii")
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
            return self._write_local(data, object_key)

    def _resolve_local_path(self, object_key: str) -> Path:
        normalized = object_key.replace("\\", "/")
        posix_key = PurePosixPath(normalized)
        windows_key = PureWindowsPath(object_key)
        if (
            not normalized
            or posix_key.is_absolute()
            or windows_key.is_absolute()
            or windows_key.drive
            or any(part in {".", ".."} for part in posix_key.parts)
        ):
            raise ValueError("Unsafe object key")
        root = self.local_dir.resolve()
        local_path = (root / Path(*posix_key.parts)).resolve()
        if not local_path.is_relative_to(root) or local_path == root:
            raise ValueError("Object key escapes the configured storage directory")
        return local_path

    def _write_local(self, data: bytes, object_key: str) -> str:
        local_path = self._resolve_local_path(object_key)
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
        if self.local_only:
            data = self._resolve_local_path(object_key).read_bytes()
        else:
            try:
                buffer = io.BytesIO()
                self.client.download_fileobj(self.bucket, object_key, buffer)
                data = buffer.getvalue()
            except Exception:
                data = self._resolve_local_path(object_key).read_bytes()
        settings = get_settings()
        is_encrypted = data.startswith(ENVELOPE_PREFIX.encode("ascii"))
        if settings.phi_encryption_enabled:
            if not is_encrypted:
                raise RuntimeError("Unencrypted PHI object encountered; refusing plaintext fallback")
            return get_phi_cipher().decrypt_bytes(data, f"storage:{object_key}")
        if is_encrypted:
            raise RuntimeError("Encrypted PHI object encountered while PHI_ENCRYPTION_ENABLED is false")
        return data

    def download_json(self, object_key: str) -> dict | list:
        return json.loads(self.download_bytes(object_key).decode("utf-8"))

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

"""Exercise the Compose storage and asynchronous-worker paths end to end."""

from __future__ import annotations

import os
import uuid

from barekat_cell_therapy.core.storage import StorageService
from barekat_cell_therapy.tasks.tasks import integration_smoke


def main() -> None:
    run_id = os.getenv("GITHUB_RUN_ID", "local")
    nonce = uuid.uuid4().hex
    payload = {"run_id": run_id, "nonce": nonce, "purpose": "compose-integration"}
    task_result = integration_smoke.apply_async(args=[payload]).get(timeout=45)
    if task_result != {"status": "ok", "payload": payload}:
        raise RuntimeError(f"Celery round-trip mismatch: {task_result!r}")

    storage = StorageService()
    object_key = f"ci-smoke/{run_id}/{nonce}.json"
    content = b'{"scope":"integration-smoke","clinical_use":false}'
    location = storage.upload_bytes(content, object_key, "application/json")
    if not location.startswith("s3://"):
        raise RuntimeError(
            "Object storage smoke test used local fallback instead of MinIO/S3: "
            f"{location}"
        )
    downloaded = storage.download_bytes(object_key)
    if downloaded != content:
        raise RuntimeError("MinIO/S3 upload-download round-trip changed object bytes.")

    print(
        {
            "celery": "passed",
            "object_storage": "passed",
            "storage_location": location,
            "clinical_use": False,
        }
    )


if __name__ == "__main__":
    main()

"""Registry of response-model candidates and explicitly validated production versions."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from barekat_cell_therapy.core.config import get_settings


def _registry_path(model_dir: str | Path | None = None) -> Path:
    base = Path(model_dir) if model_dir is not None else Path(get_settings().model_path)
    return base / "registry.json"


def load_registry(model_dir: str | Path | None = None) -> dict[str, Any]:
    """Fail closed: an absent registry means no approved production model."""
    path = _registry_path(model_dir)
    if not path.exists():
        return {"production_version": None, "versions": []}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("versions", []), list):
        raise ValueError(f"Invalid model registry structure: {path}")
    return payload


def save_registry(registry: dict[str, Any], model_dir: str | Path | None = None) -> None:
    path = _registry_path(model_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def register_model(
    version: str,
    file: str,
    metrics: dict[str, Any],
    algorithm: str = "random_forest",
    promote: bool = False,
    model_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Register a model; promotion requires independently validated evidence.

    Ordinary training writes a candidate only. A model can be promoted only
    when an independent validation report is explicitly attested and hashed.
    """
    independent_passed = metrics.get("independent_validation_passed") is True
    validation_hash = metrics.get("independent_validation_report_sha256")
    if promote and (
        not independent_passed
        or not isinstance(validation_hash, str)
        or len(validation_hash) != 64
        or any(char not in "0123456789abcdef" for char in validation_hash.lower())
    ):
        raise ValueError(
            "Model promotion is blocked: an independently validated report with "
            "a valid SHA-256 hash is required."
        )

    base = Path(model_dir) if model_dir is not None else Path(get_settings().model_path)
    model_path = base / file
    model_file_sha256 = None
    if model_path.is_file():
        digest = hashlib.sha256()
        with model_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        model_file_sha256 = digest.hexdigest()
    elif promote:
        raise ValueError(
            "Model promotion is blocked: the model artifact is missing from the registry directory."
        )

    registry = load_registry(model_dir)
    evidence_status = (
        "independent_validation_passed"
        if independent_passed and validation_hash
        else "not_independently_validated"
    )
    entry = {
        "version": version,
        "file": file,
        "model_file_sha256": model_file_sha256,
        "algorithm": algorithm,
        "status": "production" if promote else "candidate",
        "metrics": metrics,
        "evidence_status": evidence_status,
        "independent_validation_passed": bool(independent_passed and validation_hash),
        "clinical_use_authorized": False,
        "training_data_provenance": metrics.get(
            "training_data_provenance",
            {"source_classification": "unverified", "clinical_use": False},
        ),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    registry["versions"] = [
        item for item in registry.get("versions", []) if item.get("version") != version
    ]
    registry["versions"].append(entry)

    if promote:
        registry["production_version"] = version
        for item in registry["versions"]:
            if item.get("version") != version and item.get("status") == "production":
                item["status"] = "archived"
    elif registry.get("production_version") == version:
        registry["production_version"] = None

    save_registry(registry, model_dir)
    return registry

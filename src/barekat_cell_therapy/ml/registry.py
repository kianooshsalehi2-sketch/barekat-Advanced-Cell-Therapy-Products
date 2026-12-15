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


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def register_model(
    version: str,
    file: str,
    metrics: dict[str, Any],
    algorithm: str = "random_forest",
    promote: bool = False,
    model_dir: str | Path | None = None,
    independent_validation_report_file: str | None = None,
) -> dict[str, Any]:
    """Register a model; promotion requires verifiable independent evidence.

    A promotion requires the report file to live inside the model registry
    directory, its actual SHA-256 to match the supplied attestation, and the
    exact model artifact to exist. Training paths should omit the report and
    always create a candidate.
    """
    base = Path(model_dir) if model_dir is not None else Path(get_settings().model_path)
    base.mkdir(parents=True, exist_ok=True)
    model_path = base / file
    model_file_sha256 = _sha256_file(model_path) if model_path.is_file() else None

    independent_passed = metrics.get("independent_validation_passed") is True
    claimed_validation_hash = metrics.get("independent_validation_report_sha256")
    verified_report_hash = None
    validation_report_relative = None

    if independent_validation_report_file:
        report_path = Path(independent_validation_report_file)
        if not report_path.is_absolute():
            report_path = base / report_path
        try:
            report_path = report_path.resolve()
            relative_report_path = report_path.relative_to(base.resolve())
        except ValueError:
            raise ValueError(
                "Validation report must be stored inside the model registry directory."
            ) from None
        if report_path.is_file():
            verified_report_hash = _sha256_file(report_path)
            validation_report_relative = relative_report_path.as_posix()

    valid_claimed_hash = (
        isinstance(claimed_validation_hash, str)
        and len(claimed_validation_hash) == 64
        and all(char in "0123456789abcdef" for char in claimed_validation_hash.lower())
    )
    verified_independent = bool(
        independent_passed
        and valid_claimed_hash
        and verified_report_hash
        and verified_report_hash == claimed_validation_hash.lower()
    )

    if promote and not verified_independent:
        raise ValueError(
            "Model promotion is blocked: the independent validation report must exist "
            "inside the registry directory and its actual SHA-256 must match the attestation."
        )
    if promote and (not model_path.is_file() or not model_file_sha256):
        raise ValueError(
            "Model promotion is blocked: the model artifact is missing from the registry directory."
        )

    registry = load_registry(model_dir)
    evidence_status = (
        "independent_validation_passed"
        if verified_independent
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
        "independent_validation_passed": verified_independent,
        "independent_validation_report_file": validation_report_relative,
        "independent_validation_report_sha256": verified_report_hash,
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

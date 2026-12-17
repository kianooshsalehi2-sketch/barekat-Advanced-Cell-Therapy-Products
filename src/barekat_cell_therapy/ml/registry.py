"""Registry of therapeutic response model versions."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from barekat_cell_therapy.core.config import get_settings

def _registry_path(model_dir: str | Path | None = None) -> Path:
    base = Path(model_dir) if model_dir is not None else Path(get_settings().model_path)
    return base / "registry.json"

def load_registry(model_dir: str | Path | None = None) -> dict:
    path = _registry_path(model_dir)
    if not path.exists():
        return {"production_version": None, "versions": []}
    return json.loads(path.read_text(encoding="utf-8"))

def save_registry(registry: dict, model_dir: str | Path | None = None) -> None:
    path = _registry_path(model_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")

def register_model(
    version: str, file: str, metrics: dict,
    algorithm: str = "standardized_logistic_regression",
    promote: bool = False, model_dir: str | Path | None = None,
) -> dict:
    """Register a model; promotion requires an explicit independent-validation flag."""
    provenance = metrics.get("data_provenance", "unknown")
    if promote and provenance != "real_research":
        raise ValueError(
            "Production promotion requires a real_research dataset provenance"
        )
    if promote and metrics.get("independent_validation_passed") is not True:
        raise ValueError(
            "Model promotion is blocked without documented independent validation approval"
        )
    status = "production" if promote else (
        "candidate" if provenance == "real_research" else "research_only"
    )
    registry = load_registry(model_dir)
    entry = {
        "version": version, "file": file, "algorithm": algorithm,
        "status": status, "metrics": metrics,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    registry["versions"] = [
        item for item in registry.get("versions", []) if item["version"] != version
    ]
    registry["versions"].append(entry)
    if promote:
        registry["production_version"] = version
        for item in registry["versions"]:
            if item["version"] != version and item.get("status") == "production":
                item["status"] = "archived"
    else:
        registry.setdefault("production_version", None)
    save_registry(registry, model_dir)
    return registry

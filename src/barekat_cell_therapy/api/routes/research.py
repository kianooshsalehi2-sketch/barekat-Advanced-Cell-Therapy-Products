"""Read-only API endpoints for the traceable research cohort registry."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.user import User

router = APIRouter()
REPOSITORY_CATALOG_PATH = (
    Path(__file__).resolve().parents[4]
    / "data"
    / "real"
    / "candidate_studies.json"
)
CONTAINER_CATALOG_PATH = Path("/data/real/candidate_studies.json")


def _catalog_path() -> Path:
    """Resolve the mounted data volume, with an explicit environment override."""
    configured = os.getenv("CELLFORGE_RESEARCH_COHORT_CATALOG")
    if configured:
        return Path(configured)
    if CONTAINER_CATALOG_PATH.is_file():
        return CONTAINER_CATALOG_PATH
    return REPOSITORY_CATALOG_PATH

PUBLIC_FIELDS = (
    "accession",
    "role",
    "study_title",
    "population",
    "assay",
    "endpoint",
    "geo_url",
    "publication_url",
    "publication_doi",
    "status",
    "data_in_repository",
    "metadata_in_repository",
    "metadata_intake_report_file",
    "metadata_sample_mapping_review",
    "metadata_files",
    "permitted_use",
    "quality_gates",
    "public_files_inventory",
)


def _read_catalog() -> list[dict[str, Any]]:
    try:
        payload = json.loads(_catalog_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Research cohort catalog is unavailable.",
        ) from exc
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidates, list):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Research cohort catalog has an invalid structure.",
        )
    return candidates


def _safe_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    """Expose source and quality-gate metadata, never file paths or patient rows."""
    safe = {key: candidate[key] for key in PUBLIC_FIELDS if key in candidate}
    # Keep ingestion state explicit before and after the CI metadata-acquisition job.
    safe.setdefault("metadata_in_repository", False)
    safe.setdefault("metadata_sample_mapping_review", "NOT_STARTED")
    safe.setdefault("metadata_files", [])
    return safe


@router.get("/ml/research/cohorts")
def list_research_cohorts(
    _: User | None = Depends(require_role("viewer")),
) -> dict[str, Any]:
    """List discoverable CAR-T cohorts and their research-only readiness gates."""
    candidates = _read_catalog()
    return {
        "product": "CellForge",
        "scope": "research_only",
        "clinical_use": False,
        "patient_level_data_returned": False,
        "cohort_count": len(candidates),
        "cohorts": [
            _safe_candidate(candidate)
            for candidate in sorted(candidates, key=lambda item: item.get("accession", ""))
        ],
    }


@router.get("/ml/research/cohorts/{accession}")
def get_research_cohort(
    accession: str,
    _: User | None = Depends(require_role("viewer")),
) -> dict[str, Any]:
    """Return one cohort's public provenance and data-readiness metadata only."""
    normalized = accession.strip().upper()
    candidates = _read_catalog()
    candidate = next(
        (
            item
            for item in candidates
            if str(item.get("accession", "")).upper() == normalized
        ),
        None,
    )
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Research cohort not found: {normalized}",
        )
    return {
        "product": "CellForge",
        "scope": "research_only",
        "clinical_use": False,
        "patient_level_data_returned": False,
        "cohort": _safe_candidate(candidate),
    }

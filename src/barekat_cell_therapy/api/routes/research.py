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
REPOSITORY_VALIDATION_REPORT_PATH = (
    Path(__file__).resolve().parents[4]
    / "data"
    / "real"
    / "GSE325315"
    / "GSE325315_cfRNA_baseline_report.json"
)
CONTAINER_VALIDATION_REPORT_PATH = Path(
    "/data/real/GSE325315/GSE325315_cfRNA_baseline_report.json"
)
REPOSITORY_TRL5_READINESS_PATH = (
    Path(__file__).resolve().parents[4] / "data" / "trl" / "TRL5_READINESS.json"
)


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
    "source_type",
    "study_title",
    "cohort_design",
    "timepoint",
    "supplement_urls",
    "doi",
    "sra_biosample_accession_range",
    "sra_biosample_accession_count",
    "dbgap_accession",
    "sra_reconciliation_note",
    "sra_metadata_audit",
    "expression_data_in_repository",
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
    "patient_count",
    "complete_hematology_count",
    "late_neutropenic_icaht_count",
    "discovery_cohort_count",
    "test_cohort_count",
    "reported_external_auc",
    "product_code_mapping",
    "data_access",
    "development_center_count",
    "external_validation_patient_count",
    "external_validation_cohort_count",
    "external_validation_cohorts",
    "source_code_url",
    "publication_date",
    "publication_date_source",
    "publication_model_result",
    "specimen_count",
    "sample_count",
    "repository_sample_count",
    "repository_sample_type",
    "public_repository",
    "public_package_size_gb",
    "dataset_doi",
    "dataset_url",
    "linked_geo_accessions",
    "linked_geo_sample_record_count",
    "linked_geo_interpretation",
    "related_accessions",
    "related_dataset_details",
    "bcma_car_t_patient_count",
    "ide_cel_count",
    "cilta_cel_count",
    "car_t_patient_count",
    "tce_patient_count",
    "wgs_sample_count",
    "wes_sample_count",
    "scRNA_patient_count",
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


def _validation_report_path() -> Path:
    """Resolve the aggregate GSE325315 validation report from the mounted data volume."""
    configured = os.getenv("CELLFORGE_GSE325315_VALIDATION_REPORT")
    if configured:
        return Path(configured)
    if CONTAINER_VALIDATION_REPORT_PATH.is_file():
        return CONTAINER_VALIDATION_REPORT_PATH
    return REPOSITORY_VALIDATION_REPORT_PATH


@router.get("/ml/research/cohorts/{accession}/validation")
def get_research_cohort_validation(
    accession: str,
    _: User | None = Depends(require_role("viewer")),
) -> dict[str, Any]:
    """Expose aggregate research validation metrics, never patient-level predictions."""
    normalized = accession.strip().upper()
    if normalized != "GSE325315":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No research validation report is registered for: {normalized}",
        )
    report_path = _validation_report_path()
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="GSE325315 research validation report is not available yet.",
        ) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GSE325315 research validation report is unavailable or invalid.",
        ) from exc

    if not isinstance(report, dict) or not isinstance(report.get("holdout_metrics"), dict):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GSE325315 research validation report has an invalid structure.",
        )
    return {
        "product": "CellForge",
        "accession": "GSE325315",
        "scope": "research_only",
        "clinical_use": False,
        "patient_level_data_returned": False,
        "validation_status": report.get("status", "UNKNOWN"),
        "endpoint": report.get("endpoint"),
        "data_split": report.get("data_split"),
        "prespecified_signature_analysis": report.get("prespecified_signature_analysis"),
        "model_selection": {
            "best_C": report.get("model_selection", {}).get("best_C"),
            "inner_cv_mean_roc_auc": report.get("model_selection", {}).get(
                "inner_cv_mean_roc_auc"
            ),
            "selected_feature_count": report.get("model_selection", {}).get(
                "selected_feature_count"
            ),
        },
        "holdout_metrics": report["holdout_metrics"],
        "follow_up_and_censoring": report.get("follow_up_and_censoring"),
        "methodological_limits": report.get("methodological_limits", []),
        "provenance": report.get("provenance", {}),
        "production_promotion": "blocked",
    }



def _read_trl5_readiness() -> dict[str, Any]:
    """Read the public, aggregate TRL-5 gate register without user or patient records."""
    configured = os.getenv("CELLFORGE_TRL5_READINESS")
    path = Path(configured) if configured else REPOSITORY_TRL5_READINESS_PATH
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TRL-5 readiness register is unavailable or invalid.",
        ) from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or not isinstance(payload.get("gates"), list)
        or len(payload["gates"]) != 5
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TRL-5 readiness register has an invalid structure.",
        )
    return payload


@router.get("/ml/research/trl5/readiness")
def get_trl5_readiness(
    _: User | None = Depends(require_role("viewer")),
) -> dict[str, Any]:
    """Expose the five maturity gates and aggregate engineering evidence only."""
    readiness = _read_trl5_readiness()
    return {
        "product": "CellForge",
        "scope": "research_only",
        "whole_product_trl": readiness["whole_product_trl"],
        "target_trl": readiness["target_trl"],
        "acceptance_decision": readiness["acceptance_decision"],
        "reviewed_on": readiness["reviewed_on"],
        "summary": readiness["summary"],
        "gates": readiness["gates"],
        "recent_ci": readiness.get("recent_ci", {}),
        "safety": readiness.get("safety", {}),
        "clinical_use": False,
        "patient_level_data_returned": False,
    }

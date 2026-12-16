"""Registry of response-model candidates and explicitly validated production versions."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from barekat_cell_therapy.core.config import get_settings

# Production releases remain disabled until evidence can be independently recomputed
# from source cohort files and locked patient-level predictions by a controlled pipeline.
# A hash-bound JSON assertion is an integrity check, not proof that the asserted study occurred.
PRODUCTION_MODEL_RELEASE_ENABLED = False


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


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value.lower())
    )


def _is_git_sha(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) in (40, 64)
        and all(char in "0123456789abcdef" for char in value.lower())
    )


def _validate_external_report(path: Path, expected_sha256: str) -> str:
    """Verify that a release report describes a prespecified independent test.

    The report schema is intentionally strict. A hash proves file identity,
    not study validity; this function also checks endpoint separation,
    patient overlap, locked validation, prespecified acceptance criteria,
    cohort counts, metrics, confidence intervals and source revision hashes.
    """
    if not path.is_file():
        raise ValueError("Independent validation report file does not exist.")
    actual_hash = _sha256_file(path)
    if actual_hash != expected_sha256.lower():
        raise ValueError("Independent validation report actual SHA-256 does not match.")

    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Independent validation report is not valid JSON.") from exc
    if not isinstance(report, dict):
        raise ValueError("Independent validation report must be a JSON object.")

    if report.get("schema_version") != 1:
        raise ValueError("Unsupported independent validation report schema.")
    if report.get("validation_scope") != "independent_external":
        raise ValueError("Validation report must declare independent_external scope.")
    if report.get("validation_status") != "PASS":
        raise ValueError("Independent validation report status is not PASS.")
    training_cohort = report.get("training_cohort_accession")
    validation_cohort = report.get("validation_cohort_accession")
    if (
        not isinstance(training_cohort, str)
        or not training_cohort.strip()
        or not isinstance(validation_cohort, str)
        or not validation_cohort.strip()
        or training_cohort.strip().casefold() == validation_cohort.strip().casefold()
    ):
        raise ValueError("Training and validation cohorts must be named and distinct.")
    if report.get("patient_overlap_check") != "PASS" or report.get("patient_overlap_count") != 0:
        raise ValueError("Patient-level overlap must be explicitly checked and equal zero.")
    if report.get("feature_selection_on_validation_cohort") is not False:
        raise ValueError("Feature selection on the validation cohort must be explicitly false.")
    if report.get("threshold_prespecified") is not True:
        raise ValueError("The prediction threshold must be prespecified.")
    if report.get("acceptance_criteria_pre_registered") is not True:
        raise ValueError("Validation acceptance criteria must be prespecified.")
    endpoint = report.get("endpoint_definition")
    if not isinstance(endpoint, str) or len(endpoint.strip()) < 12:
        raise ValueError("A concrete validation endpoint definition is required.")

    counts = report.get("cohort_counts")
    if not isinstance(counts, dict):
        raise ValueError("Validation cohort counts are required.")
    try:
        patients = int(counts["n_patients"])
        positive = int(counts["n_positive"])
        negative = int(counts["n_negative"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Validation cohort counts are incomplete.") from exc
    if patients <= 0 or positive <= 0 or negative <= 0 or positive + negative != patients:
        raise ValueError("Validation cohort counts are inconsistent or contain an empty class.")

    metric_names = (
        "roc_auc",
        "average_precision",
        "balanced_accuracy",
        "brier_score",
        "sensitivity",
        "specificity",
    )
    metrics = report.get("metrics")
    intervals = report.get("confidence_intervals_95")
    if not isinstance(metrics, dict) or not isinstance(intervals, dict):
        raise ValueError("Metrics and 95% confidence intervals are required.")
    for name in metric_names:
        value = metrics.get(name)
        interval = intervals.get(name)
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not 0 <= float(value) <= 1
        ):
            raise ValueError(f"Validation metric {name} must be a finite value between 0 and 1.")
        if (
            not isinstance(interval, list)
            or len(interval) != 2
            or any(
                not isinstance(bound, (int, float))
                or isinstance(bound, bool)
                or not 0 <= float(bound) <= 1
                for bound in interval
            )
            or float(interval[0]) > float(interval[1])
        ):
            raise ValueError(f"Metric {name} requires a valid 95% confidence interval.")

    if not _is_sha256(report.get("data_manifest_sha256")):
        raise ValueError("Validation report must contain a source-data manifest SHA-256.")
    if not _is_git_sha(report.get("code_commit_sha")):
        raise ValueError("Validation report must contain a code commit SHA.")

    return actual_hash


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
    if promote and not PRODUCTION_MODEL_RELEASE_ENABLED:
        raise ValueError(
            "Production model promotion is disabled: the current validation report is "
            "self-attested and is not independently recomputed from source cohort data "
            "and locked patient-level predictions. Keep this model in candidate state."
        )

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
    verified_independent = False
    if (
        independent_passed
        and valid_claimed_hash
        and independent_validation_report_file
        and validation_report_relative
    ):
        verified_report_hash = _validate_external_report(
            base / validation_report_relative,
            claimed_validation_hash,
        )
        verified_independent = True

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

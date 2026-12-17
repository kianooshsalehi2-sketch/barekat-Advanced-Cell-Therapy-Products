#!/usr/bin/env python3
"""Validate curated real cohorts and synthetic fixtures without pooling identities."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def verify_file(root: Path, item: dict[str, Any], label: str) -> Path:
    relative = Path(item["filename"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Unsafe {label} path in provenance manifest")
    path = root / relative
    if not path.is_file():
        raise FileNotFoundError(f"{label} is missing: {path}")
    if path.stat().st_size != item["bytes"] or sha(path) != item["sha256"]:
        raise ValueError(f"{label} byte-size/SHA-256 mismatch: {path.name}")
    return path


def verify_gse290722(root: Path) -> dict[str, Any]:
    cohort_dir = root / "data/real/GSE290722"
    report_path = cohort_dir / "GSE290722_intake_report.json"
    if not report_path.is_file():
        raise FileNotFoundError("GSE290722 intake report is missing")
    report = json.loads(report_path.read_text(encoding="utf-8"))

    if report.get("accession") != "GSE290722":
        raise ValueError("GSE290722 study identity mismatch")
    if report.get("clinical_use") is not False:
        raise ValueError("GSE290722 clinical-use guard failed")
    if report.get("model_training") != "NOT_PERFORMED":
        raise ValueError("GSE290722 intake must not train a model")
    if report.get("external_validation") != "NOT_PERFORMED":
        raise ValueError("GSE290722 intake must not claim external validation")
    if report.get("prohibited_misinterpretation") != "R means Relapsed, not Responder.":
        raise ValueError("GSE290722 response-label semantics were changed")

    for key, record in report["source_files"].items():
        verify_file(cohort_dir, record, f"GSE290722 source {key}")

    series = report["series_matrix"]
    verify_file(cohort_dir, series, "GSE290722 sample manifest")
    if series["sample_count"] != 184:
        raise ValueError("GSE290722 sample manifest must contain 184 GSM records")
    if series["sample_count_matches_geo_snapshot"] is not True:
        raise ValueError("GSE290722 sample count does not match the GEO snapshot")
    if series["unique_participant_aliases_in_sample_titles"] != 32:
        raise ValueError("GSE290722 sample aliases do not reconcile to 32 patients")

    patient = report["patient_level_manifest"]
    verify_file(cohort_dir, patient, "GSE290722 patient-level manifest")
    expected_labels = {"LtR": 13, "R": 8, "NR": 8, "Unknown": 3}
    if patient["patient_response_counts"] != expected_labels:
        raise ValueError("GSE290722 patient response counts changed")
    if patient["published_outcome_counts_match"] is not True:
        raise ValueError("GSE290722 published outcome counts do not match")
    if patient["unique_baseline_participants_mapped"] != 32:
        raise ValueError("GSE290722 baseline mapping must account for 32 aliases")
    if patient["baseline_metadata_mapping_coverage"] != 1.0:
        raise ValueError("GSE290722 baseline mapping is incomplete")
    if patient["baseline_cell_crosswalk_rows"] != 156548:
        raise ValueError("GSE290722 baseline crosswalk count changed")
    if patient["unmatched_baseline_metadata_rows"] != 0:
        raise ValueError("GSE290722 has unmatched baseline metadata rows")
    if patient["conflicting_response_participants"]:
        raise ValueError("GSE290722 has conflicting participant response labels")
    if patient["per_cell_rows"] != 405775:
        raise ValueError("GSE290722 per-cell metadata row count changed")

    expression = report["baseline_processed_expression"]
    crosswalk = report["baseline_cell_crosswalk"]
    files = report["baseline_sample_source_files"]
    if expression["retained"] is not True:
        raise ValueError("GSE290722 processed expression is not retained")
    if expression["directory"] != "baseline_rna":
        raise ValueError("GSE290722 retained expression directory changed")
    if expression["expression_values_used_for_model_training"] is not False:
        raise ValueError("GSE290722 expression must not be used for model training")
    if expression["expression_values_read_by_crosswalk"] is not False:
        raise ValueError("GSE290722 crosswalk must remain header-only")
    if expression["file_count"] != 32 or len(files) != 32:
        raise ValueError("Expected 32 retained GSE290722 baseline RNA files")
    if crosswalk["retained_file_count"] != 32:
        raise ValueError("GSE290722 retained baseline file count differs")
    if crosswalk["baseline_sample_count"] != 32:
        raise ValueError("GSE290722 baseline sample count differs")
    if crosswalk["ambiguous_crosswalk_cell_ids"] != 0:
        raise ValueError("GSE290722 contains ambiguous baseline Cell.id mappings")

    total_bytes = 0
    retained_names: set[str] = set()
    for item in files:
        relative = Path(item["artifact_path"])
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or not relative.parts
            or relative.parts[0] != "baseline_rna"
        ):
            raise ValueError("Unsafe GSE290722 retained-matrix artifact path")
        path = cohort_dir / relative
        if not path.is_file():
            raise FileNotFoundError(
                f"GSE290722 baseline expression file missing: {relative}"
            )
        if path.stat().st_size != item["bytes"] or sha(path) != item["sha256"]:
            raise ValueError(
                f"GSE290722 baseline expression hash mismatch: {relative.name}"
            )
        total_bytes += path.stat().st_size
        retained_names.add(relative.name)

    if len(retained_names) != 32 or total_bytes != expression["bytes"]:
        raise ValueError("GSE290722 retained expression inventory mismatch")
    if total_bytes != 342594688:
        raise ValueError(f"GSE290722 baseline expression bytes changed: {total_bytes}")
    if crosswalk["retained_bytes"] != total_bytes:
        raise ValueError("GSE290722 retained expression byte total disagrees")
    if crosswalk["downloaded_bytes"] != total_bytes:
        raise ValueError("GSE290722 downloaded expression byte total disagrees")

    registry_path = root / "data/real/candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        (item for item in registry["candidates"] if item["accession"] == "GSE290722"),
        None,
    )
    if candidate is None:
        raise ValueError("GSE290722 is absent from the source cohort registry")
    if candidate.get("data_in_ci_artifact") is not True:
        raise ValueError("GSE290722 CI-artifact availability is not declared")
    if candidate.get("processed_baseline_expression_in_ci_artifact") is not True:
        raise ValueError("GSE290722 expression artifact availability is not declared")
    if candidate.get("data_in_repository") is not False:
        raise ValueError("GSE290722 must not claim raw data is committed to Git")
    if candidate.get("clinical_use") is True:
        raise ValueError("GSE290722 cannot be enabled for clinical use")

    return {
        "accession": "GSE290722",
        "status": "PASS",
        "geo_sample_records": series["sample_count"],
        "baseline_rna_files_retained": len(files),
        "baseline_rna_bytes": total_bytes,
        "baseline_cell_ids": crosswalk["baseline_cell_count"],
        "per_cell_metadata_rows": patient["per_cell_rows"],
        "baseline_participants_mapped": patient["unique_baseline_participants_mapped"],
        "baseline_mapping_coverage": patient["baseline_metadata_mapping_coverage"],
        "outcome_counts": patient["patient_response_counts"],
        "model_training": "NOT_PERFORMED",
        "external_validation": "NOT_PERFORMED",
        "clinical_use": False,
        "raw_fastq_retrieved": False,
    }


def verify_gse290722_feature_map(feature_map: list[dict[str, str]]) -> dict[str, Any]:
    """Validate GSE290722's PBMC-only mappings without implying cfRNA compatibility."""
    if not feature_map:
        raise ValueError("Combined feature map is empty")
    headers = set(feature_map[0])
    if "source_GSE290722" not in headers:
        raise ValueError("Feature map does not include GSE290722")

    composition = next(
        (
            row for row in feature_map
            if row["feature"] == "Baseline PBMC immune-cell composition"
        ),
        None,
    )
    if (
        composition is None
        or composition["source_GSE290722"]
        != "measured baseline single-cell matrices and annotations"
    ):
        raise ValueError("GSE290722 PBMC composition mapping is missing")

    annotations = next(
        (
            row for row in feature_map
            if row["feature"] == "PBMC cell type and compartment annotations"
        ),
        None,
    )
    if (
        annotations is None
        or annotations["source_GSE290722"] != "per-cell author metadata"
    ):
        raise ValueError("GSE290722 per-cell annotation mapping is missing")

    rule = composition.get("rule", "").lower()
    if "do not merge with cfrna" not in rule or "protein assays" not in rule:
        raise ValueError(
            "GSE290722 feature map must prohibit cross-modality PBMC/cfRNA/protein pooling"
        )

    cf_rna = next(
        (row for row in feature_map if row["feature"] == "Pretreatment plasma cfRNA expression"),
        None,
    )
    if (
        cf_rna is None
        or cf_rna["source_GSE290722"] != "no"
        or cf_rna["source_GSE325315"] != "measured raw gene counts (91 patients)"
    ):
        raise ValueError(
            "GSE290722 must remain excluded from the pretreatment plasma cfRNA feature track"
        )

    return {
        "status": "PASS",
        "gse290722_pbmc_composition_mapping": True,
        "gse290722_per_cell_annotation_mapping": True,
        "gse290722_in_cfRNA_feature_track": False,
        "cross_modality_pooling": False,
    }


def main() -> int:
    real_dir = ROOT / "data/real/JCI207142_WRS"
    jci_report = json.loads(
        (real_dir / "validation_report.json").read_text(encoding="utf-8")
    )
    jci_csv = real_dir / "JCI207142_WRS_patient_level.csv"
    jci_source = real_dir / "JCI207142.sdval.xlsx"
    _, jci_rows = read_csv(jci_csv)

    if not jci_source.is_file() or jci_source.stat().st_size != jci_report["source"]["bytes"]:
        raise ValueError("Original JCI supporting workbook is missing or has the wrong size")
    if sha(jci_source) != jci_report["source"]["sha256"]:
        raise ValueError("Original JCI XLSX SHA-256 mismatch")
    if len(jci_rows) != 41 or jci_report["record_count"] != 41:
        raise ValueError("JCI curated record count mismatch")
    if sha(jci_csv) != jci_report["derived_csv"]["sha256"]:
        raise ValueError("JCI curated CSV SHA-256 mismatch")
    if any(row["clinical_use"] != "false" for row in jci_rows):
        raise ValueError("JCI rows must remain research-only")
    if jci_report["source_row_keys_are_publisher_patient_ids"] is not False:
        raise ValueError("JCI identity limitation was removed")

    gse290722 = verify_gse290722(ROOT)

    synthetic_dir = ROOT / "data/synthetic"
    synthetic_path = synthetic_dir / "synthetic_patients.csv"
    synthetic_manifest = json.loads(
        (synthetic_dir / "manifest.json").read_text(encoding="utf-8")
    )
    synthetic_headers, synthetic_rows = read_csv(synthetic_path)
    if (
        len(synthetic_rows) != 300
        or synthetic_manifest["rows"] != 300
        or sha(synthetic_path) != synthetic_manifest["sha256"]
    ):
        raise ValueError("Synthetic dataset manifest/count/hash mismatch")
    if (
        synthetic_manifest["synthetic_only"] is not True
        or synthetic_manifest["clinical_use"] is not False
    ):
        raise ValueError("Synthetic provenance/use flags are invalid")
    if "Neurological_Toxicity" not in synthetic_headers:
        raise ValueError("Synthetic binary neurological field is missing")
    if any(row["Neurological_Toxicity"] not in {"0", "1"} for row in synthetic_rows):
        raise ValueError("Synthetic neurological field must remain binary")
    if any("WRS" in col.upper() or "IL6" in col.upper() for col in synthetic_headers):
        raise ValueError("Synthetic dataset must not imply measured WRS/IL-6")

    _, catalog = read_csv(ROOT / "data/combined/cohort_catalog.csv")
    cohorts = {row["cohort_id"]: row for row in catalog}
    required = {
        "GSE290722",
        "GSE325315",
        "JCI207142-WRS",
        "CELLFORGE-SYNTHETIC-CAR-T-300",
    }
    if not required.issubset(cohorts):
        raise ValueError("Combined cohort catalog is missing a core dataset")
    if any(
        cohorts[key]["source_type"] != "real"
        for key in ("GSE290722", "GSE325315", "JCI207142-WRS")
    ):
        raise ValueError("A real cohort is misclassified in the combined catalog")
    if cohorts["CELLFORGE-SYNTHETIC-CAR-T-300"]["source_type"] != "synthetic":
        raise ValueError("Synthetic cohort is misclassified in the combined catalog")

    _, feature_map = read_csv(ROOT / "data/combined/feature_map.csv")
    gse290722_feature_map = verify_gse290722_feature_map(feature_map)

    result = {
        "status": "PASS",
        "clinical_use": False,
        "gse290722": gse290722,
        "gse290722_feature_map": gse290722_feature_map,
        "jci207142_real_rows": len(jci_rows),
        "synthetic_rows": len(synthetic_rows),
        "catalog_cohorts": len(catalog),
        "real_and_synthetic_rows_pooled": False,
        "jci_identity_crosswalk_present": False,
        "synthetic_neurotoxicity_mapped_to_icans_grade": False,
        "jci_source_sha256": jci_report["source"]["sha256"],
        "jci_curated_sha256": sha(jci_csv),
        "synthetic_sha256": sha(synthetic_path),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

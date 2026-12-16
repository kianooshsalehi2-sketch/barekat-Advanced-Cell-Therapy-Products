#!/usr/bin/env python3
"""Audit the public GSE290722 PBMC response metadata without model training.

The author-supplied metadata is per-cell and is aggregated to participant_id.
Study-specific response labels are LtR=long-term responder, R=relapsed and
NR=non-responder. In particular, R must never be interpreted as responder.
Raw FASTQ data are not downloaded.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from barekat_cell_therapy.core.network import open_public_https

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "real" / "GSE290722"
FILES = {
    "series_matrix": {
        "filename": "GSE290722_series_matrix.txt.gz",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE290nnn/"
            "GSE290722/matrix/GSE290722_series_matrix.txt.gz"
        ),
        "max_bytes": 16 * 1024 * 1024,
    },
    "author_metadata": {
        "filename": "GSE290722_metadata.csv.gz",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE290nnn/"
            "GSE290722/suppl/GSE290722_metadata.csv.gz"
        ),
        "max_bytes": 512 * 1024 * 1024,
    },
}
EXPECTED_GEO_SAMPLES = 184
PUBLISHED_OUTCOME_COUNTS = {"LtR": 13, "R": 8, "NR": 8}
RESPONSE_LABELS = {
    "LtR": "Long-term responder",
    "R": "Relapsed",
    "NR": "Non-responder",
    "Unknown": "Unknown",
}
SOURCE_EXCLUSIONS = {"P13": "insufficient single-cell yield"}
MAX_MATRIX_BYTES = 64 * 1024 * 1024
MAX_METADATA_ROWS = 30_000_000
SUBJECT_PATTERN = re.compile(r"\b(P[0-9]{1,3})\b", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 digest for a source or derived file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def acquire_public_file(
    url: str, destination: Path, max_bytes: int, force: bool
) -> dict[str, Any]:
    """Download an allow-listed HTTPS source atomically and enforce a size cap."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size and not force:
        size = destination.stat().st_size
        if size > max_bytes:
            raise ValueError(f"Existing source exceeds size limit: {destination.name}")
        return {
            "bytes": size,
            "sha256": sha256_file(destination),
            "downloaded": False,
        }

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url, headers={"User-Agent": "CellForge-GEO-intake/1.0"}
    )
    total_bytes = 0
    try:
        with open_public_https(request, timeout=180) as response:
            with temporary.open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise ValueError(f"Download exceeded configured limit: {url}")
                    output.write(chunk)
        if total_bytes == 0:
            raise ValueError(f"Downloaded source is empty: {url}")
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "bytes": total_bytes,
        "sha256": sha256_file(destination),
        "downloaded": True,
    }


def parse_series_matrix(source: Path, output_csv: Path) -> dict[str, Any]:
    """Create a minimized GEO sample manifest from Series Matrix annotations."""
    fields: dict[str, list[str]] = {}
    occurrences: Counter[str] = Counter()
    consumed_bytes = 0

    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as stream:
        for line in stream:
            consumed_bytes += len(line.encode("utf-8"))
            if consumed_bytes > MAX_MATRIX_BYTES:
                raise ValueError("GSE290722 Series Matrix exceeds decompressed-size limit")
            if not line.startswith("!Sample_"):
                continue

            parsed = next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))
            if len(parsed) < 2:
                continue
            key = parsed[0]
            occurrences[key] += 1
            suffix = occurrences[key]
            stored_key = key if suffix == 1 else f"{key}_{suffix}"
            fields[stored_key] = parsed[1:]

    accessions = fields.get("!Sample_geo_accession")
    titles = fields.get("!Sample_title")
    if not accessions or not titles or len(accessions) != len(titles):
        raise ValueError("GSE290722 Series Matrix lacks aligned accessions and titles")
    if len(accessions) != len(set(accessions)):
        raise ValueError("Duplicate GSE290722 GEO sample accessions")

    records: list[dict[str, str]] = []
    for accession, title in zip(accessions, titles, strict=True):
        alias_match = SUBJECT_PATTERN.search(title)
        lowered_title = title.lower()
        if "tcr" in lowered_title:
            modality = "TCR"
        elif "rna" in lowered_title:
            modality = "RNA"
        else:
            modality = "UNRESOLVED"

        timepoint = "UNRESOLVED"
        timepoint_patterns = (
            ("leukapheresis", "baseline"),
            ("4wk post-car t", "week_4"),
            ("6mo post-car t", "month_6"),
            ("12mo post-car t", "month_12"),
        )
        for pattern, normalized in timepoint_patterns:
            if pattern in lowered_title:
                timepoint = normalized
                break

        records.append(
            {
                "geo_accession": accession,
                "sample_title": title,
                "participant_alias": (
                    alias_match.group(1).upper() if alias_match else ""
                ),
                "modality": modality,
                "timepoint": timepoint,
            }
        )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_csv.with_suffix(output_csv.suffix + ".part")
    fieldnames = [
        "geo_accession",
        "sample_title",
        "participant_alias",
        "modality",
        "timepoint",
    ]
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    os.replace(temporary, output_csv)

    aliases = [row["participant_alias"] for row in records if row["participant_alias"]]
    return {
        "filename": output_csv.name,
        "bytes": output_csv.stat().st_size,
        "sha256": sha256_file(output_csv),
        "sample_count": len(records),
        "expected_sample_count": EXPECTED_GEO_SAMPLES,
        "sample_count_matches_geo_snapshot": len(records) == EXPECTED_GEO_SAMPLES,
        "unique_participant_aliases": len(set(aliases)),
        "missing_participant_aliases": sum(
            not row["participant_alias"] for row in records
        ),
        "modality_counts": dict(sorted(Counter(row["modality"] for row in records).items())),
        "timepoint_counts": dict(sorted(Counter(row["timepoint"] for row in records).items())),
        "annotation_fields_seen": sorted(fields),
    }


def normalize_response_code(value: str) -> str:
    """Preserve author response codes without reversing the study's R meaning."""
    value = value.strip()
    if value in RESPONSE_LABELS:
        return value
    if value.lower() in {"", "na", "nan", "unk", "unknown"}:
        return "Unknown"
    return "UNRECOGNIZED"


def normalize_timepoint(value: str) -> str:
    """Map known author collection labels to controlled timepoint values."""
    lowered = value.strip().lower()
    patterns = (
        ("leukapheresis", "baseline"),
        ("baseline", "baseline"),
        ("4wk", "week_4"),
        ("6mo", "month_6"),
        ("12mo", "month_12"),
    )
    for pattern, normalized in patterns:
        if pattern in lowered:
            return normalized
    return re.sub(r"\s+", "_", lowered) if lowered else "UNRESOLVED"


def parse_author_metadata(source: Path, output_csv: Path) -> dict[str, Any]:
    """Aggregate author-supplied per-cell annotations at patient level."""
    patients: dict[str, dict[str, Any]] = {}
    seen_cell_ids: set[str] = set()
    response_cell_counts: Counter[str] = Counter()
    major_alias_cell_counts: Counter[str] = Counter()
    rows_seen = 0
    required_columns = {"cell.id", "participant_id", "response", "timepoint_final"}

    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(
            stream, delimiter=" ", quotechar='"', skipinitialspace=True
        )
        header = next(reader, None)
        while header and not any(value.strip() for value in header):
            header = next(reader, None)
        if not header:
            raise ValueError("GSE290722 author metadata is empty")

        normalized_columns = [column.strip().lower() for column in header]
        missing_columns = required_columns - set(normalized_columns)
        if missing_columns:
            raise ValueError(
                f"Missing GSE290722 columns: {sorted(missing_columns)}"
            )

        column_indexes = {
            column: normalized_columns.index(column) for column in required_columns
        }
        major_alias_index = (
            normalized_columns.index("major_alias")
            if "major_alias" in normalized_columns
            else None
        )

        for row in reader:
            if not row or not any(value.strip() for value in row):
                continue
            rows_seen += 1
            if rows_seen > MAX_METADATA_ROWS:
                raise ValueError("GSE290722 metadata exceeded the configured row limit")
            if len(row) != len(header):
                raise ValueError(
                    f"GSE290722 metadata row {rows_seen} has invalid field count"
                )

            cell_id = row[column_indexes["cell.id"]].strip()
            participant_id = row[column_indexes["participant_id"]].strip()
            response_code = normalize_response_code(
                row[column_indexes["response"]]
            )
            timepoint = normalize_timepoint(
                row[column_indexes["timepoint_final"]]
            )
            if not cell_id or not participant_id:
                raise ValueError(
                    f"Missing Cell.id or participant_id at row {rows_seen}"
                )
            if cell_id in seen_cell_ids:
                raise ValueError(f"Duplicate GSE290722 Cell.id: {cell_id}")
            seen_cell_ids.add(cell_id)
            response_cell_counts[response_code] += 1

            if major_alias_index is not None:
                major_alias = row[major_alias_index].strip() or "UNASSIGNED"
                major_alias_cell_counts[major_alias] += 1

            patient = patients.setdefault(
                participant_id,
                {
                    "response_codes": set(),
                    "timepoints": Counter(),
                    "baseline_cell_count": 0,
                    "cell_count": 0,
                },
            )
            patient["response_codes"].add(response_code)
            patient["timepoints"][timepoint] += 1
            patient["cell_count"] += 1
            if timepoint == "baseline":
                patient["baseline_cell_count"] += 1

    if rows_seen == 0:
        raise ValueError("GSE290722 author metadata has no data rows")

    conflicting_participants = sorted(
        participant_id
        for participant_id, item in patients.items()
        if len(item["response_codes"]) != 1
    )
    if conflicting_participants:
        raise ValueError(
            "Multiple author response labels for participant(s): "
            + ", ".join(conflicting_participants[:10])
        )

    patient_records: list[dict[str, str | int]] = []
    patient_label_counts: Counter[str] = Counter()
    for participant_id, patient in sorted(patients.items()):
        response_code = next(iter(patient["response_codes"]))
        patient_label_counts[response_code] += 1
        patient_records.append(
            {
                "participant_id": participant_id,
                "response_code": response_code,
                "response_label": RESPONSE_LABELS.get(
                    response_code, "UNRECOGNIZED"
                ),
                "source_exclusion": SOURCE_EXCLUSIONS.get(participant_id, ""),
                "cell_count": patient["cell_count"],
                "timepoints": ";".join(
                    f"{key}:{value}"
                    for key, value in sorted(patient["timepoints"].items())
                ),
                "baseline_cell_count": patient["baseline_cell_count"],
            }
        )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_csv.with_suffix(output_csv.suffix + ".part")
    fieldnames = [
        "participant_id",
        "response_code",
        "response_label",
        "source_exclusion",
        "cell_count",
        "timepoints",
        "baseline_cell_count",
    ]
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(patient_records)
    os.replace(temporary, output_csv)

    observed_outcome_counts = {
        label: patient_label_counts.get(label, 0)
        for label in PUBLISHED_OUTCOME_COUNTS
    }
    return {
        "filename": output_csv.name,
        "bytes": output_csv.stat().st_size,
        "sha256": sha256_file(output_csv),
        "per_cell_rows": rows_seen,
        "unique_cell_ids": len(seen_cell_ids),
        "unique_participants": len(patients),
        "patient_response_counts": dict(sorted(patient_label_counts.items())),
        "expected_outcome_counts": PUBLISHED_OUTCOME_COUNTS,
        "observed_outcome_counts": observed_outcome_counts,
        "published_outcome_counts_match": (
            observed_outcome_counts == PUBLISHED_OUTCOME_COUNTS
        ),
        "source_excluded_patients": SOURCE_EXCLUSIONS,
        "participants_with_baseline_cells": sum(
            row["baseline_cell_count"] > 0 for row in patient_records
        ),
        "response_cell_counts": dict(sorted(response_cell_counts.items())),
        "major_alias_cell_counts": dict(sorted(major_alias_cell_counts.items())),
        "response_code_map": RESPONSE_LABELS,
        "critical_semantics": "R=Relapsed; never interpret R as Responder",
        "unit_of_independence": (
            "participant_id; per-cell observations are not independent patients"
        ),
    }


def process(output_dir: Path, force: bool = False) -> dict[str, Any]:
    """Acquire the two public processed files and write a provenance report."""
    output_dir.mkdir(parents=True, exist_ok=True)
    source_files: dict[str, Any] = {}
    local_paths: dict[str, Path] = {}

    for source_name, specification in FILES.items():
        path = output_dir / specification["filename"]
        metadata = acquire_public_file(
            specification["url"],
            path,
            specification["max_bytes"],
            force,
        )
        source_files[source_name] = {
            "filename": specification["filename"],
            "source_url": specification["url"],
            **metadata,
        }
        local_paths[source_name] = path

    series_manifest = parse_series_matrix(
        local_paths["series_matrix"],
        output_dir / "GSE290722_sample_manifest.csv",
    )
    patient_manifest = parse_author_metadata(
        local_paths["author_metadata"],
        output_dir / "GSE290722_patient_manifest.csv",
    )
    readiness = (
        "BLOCKED_PUBLISHED_OUTCOME_COUNTS_MISMATCH"
        if not patient_manifest["published_outcome_counts_match"]
        else "PENDING_PATIENT_IDENTITY_AND_FEATURE_HARMONISATION"
    )

    report = {
        "schema_version": 1,
        "accession": "GSE290722",
        "study_title": (
            "Durable response to CAR T is associated with elevated activation "
            "and clonotypic expansion of the cytotoxic native T cell repertoire"
        ),
        "publication_doi": "10.1038/s41467-025-59904-x",
        "source": "NCBI GEO author-supplied processed metadata",
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_files": source_files,
        "series_matrix": series_manifest,
        "patient_level_manifest": patient_manifest,
        "published_cohort": {
            "enrolled_patients": 32,
            "outcome_consent_patients": 29,
            "outcome_counts": PUBLISHED_OUTCOME_COUNTS,
            "source_exclusions": SOURCE_EXCLUSIONS,
            "doublet_cells_removed_by_authors": 10677,
        },
        "independence_and_compatibility": {
            "relative_to_GSE267097": (
                "Distinct published study/source centre; patient-level cross-study "
                "overlap has not been assessed."
            ),
            "assay_compatibility": (
                "Longitudinal PBMC single-cell RNA/TCR; not plasma cfRNA and not "
                "direct validation of GSE325315."
            ),
            "permitted_next_step": (
                "Baseline-only participant-level PBMC feature/signature transfer "
                "after patient, endpoint and feature harmonisation."
            ),
        },
        "readiness": readiness,
        "model_training": "NOT_PERFORMED",
        "external_validation": "NOT_PERFORMED",
        "clinical_use": False,
        "production_promotion": "BLOCKED",
        "response_code_map": RESPONSE_LABELS,
        "prohibited_misinterpretation": "R means Relapsed, not Responder.",
    }
    report_path = output_dir / "GSE290722_intake_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    report = process(args.output_dir, force=args.force)
    registry_path = ROOT / "data" / "real" / "candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        item for item in registry["candidates"]
        if item["accession"] == "GSE290722"
    )
    patient_manifest = report["patient_level_manifest"]
    candidate["metadata_in_repository"] = False
    candidate["metadata_sample_mapping_review"] = report["readiness"]
    candidate["cohort_design"]["observed_metadata_participants"] = (
        patient_manifest["unique_participants"]
    )
    candidate["cohort_design"]["observed_outcome_label_counts"] = (
        patient_manifest["patient_response_counts"]
    )
    candidate["status"] = report["readiness"].lower()
    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    print("GSE290722 audit completed; no model training or validation performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Verify SHA-256 and cohort-scope invariants for toxicity metadata-only intakes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_ROOT = ROOT / "data" / "real"
EXPECTED_ACCESSIONS = ("GSE269379", "GSE216005")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_one(accession: str, data_root: Path, candidates: dict[str, dict]) -> dict[str, Any]:
    folder = data_root / accession
    report_path = folder / "metadata_intake_report.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"{accession}: metadata intake report is missing.")
    report = json.loads(report_path.read_text(encoding="utf-8"))

    if report.get("accession") != accession:
        raise ValueError(f"{accession}: report accession mismatch.")
    if report.get("scope") != "public_sample_metadata_only":
        raise ValueError(f"{accession}: report scope is not metadata-only.")
    if report.get("patient_level_endpoint_mapping") != "NOT_PERFORMED":
        raise ValueError(f"{accession}: report must explicitly state patient mapping was not performed.")
    if report.get("clinical_event_label_mapping") != "NOT_PERFORMED":
        raise ValueError(f"{accession}: report must explicitly state event label mapping was not performed.")
    if report.get("model_training") != "NOT_PERFORMED" or report.get("clinical_use") is not False:
        raise ValueError(f"{accession}: research-only safeguards are missing.")

    file_records = report.get("files")
    if not isinstance(file_records, dict) or not file_records:
        raise ValueError(f"{accession}: no metadata source files are recorded.")

    verified_files: list[dict[str, Any]] = []
    for role, record in file_records.items():
        source_path = folder / record["source_filename"]
        if not source_path.is_file():
            raise FileNotFoundError(f"{accession}/{role}: source file is missing.")
        source_bytes = source_path.stat().st_size
        source_hash = sha256_file(source_path)
        if source_bytes != record.get("source_bytes") or source_hash != record.get("source_sha256"):
            raise ValueError(f"{accession}/{role}: source file size or SHA-256 mismatch.")

        extracted = record.get("metadata_extract")
        if not isinstance(extracted, dict):
            raise ValueError(f"{accession}/{role}: extracted metadata summary is missing.")
        extract_path = folder / extracted["filename"]
        if not extract_path.is_file():
            raise FileNotFoundError(f"{accession}/{role}: extracted CSV is missing.")
        extract_bytes = extract_path.stat().st_size
        extract_hash = sha256_file(extract_path)
        if extract_bytes != extracted.get("bytes") or extract_hash != extracted.get("sha256"):
            raise ValueError(f"{accession}/{role}: extracted CSV size or SHA-256 mismatch.")

        # Validate the actual extracted records against the intake report. This
        # prevents a stale or fabricated sample_count from passing validation.
        delimiter = extracted.get("delimiter", ",")
        if delimiter not in {",", "\\t"}:
            raise ValueError(f"{accession}/{role}: unsupported extracted CSV delimiter.")
        with extract_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            try:
                header = next(reader)
            except StopIteration as exc:
                raise ValueError(f"{accession}/{role}: extracted CSV is empty.") from exc
            if not header or any(not item.strip() for item in header[1:]):
                raise ValueError(f"{accession}/{role}: extracted CSV has invalid headers.")
            declared_columns = extracted.get("column_count")
            if (
                declared_columns is not None
                and declared_columns != len(header)
            ):
                raise ValueError(
                    f"{accession}/{role}: report declares {declared_columns} columns, "
                    f"but extracted file contains {len(header)}."
                )
            actual_row_count = sum(1 for row in reader if row)

        declared_row_count = (
            extracted.get("sample_count")
            if role == "series_matrix"
            else extracted.get("row_count")
        )
        if not isinstance(declared_row_count, int) or isinstance(declared_row_count, bool):
            raise ValueError(f"{accession}/{role}: declared extracted row count is missing.")
        if actual_row_count != declared_row_count:
            raise ValueError(
                f"{accession}/{role}: report declares {declared_row_count} records, "
                f"but extracted CSV contains {actual_row_count}."
            )

        verified_files.append(
            {
                "role": role,
                "source_bytes": source_bytes,
                "source_sha256": source_hash,
                "extract_bytes": extract_bytes,
                "extract_sha256": extract_hash,
                "row_count": actual_row_count,
            }
        )

    candidate = candidates.get(accession)
    if candidate is None:
        raise ValueError(f"{accession}: candidate registry entry is missing.")
    if candidate.get("metadata_in_repository") is not True:
        raise ValueError(f"{accession}: candidate registry has not recorded metadata ingestion.")
    if candidate.get("metadata_sample_mapping_review") != "PENDING":
        raise ValueError(f"{accession}: sample mapping review status is not explicit.")
    expected_report_path = (Path("data") / "real" / accession / report_path.name).as_posix()
    if candidate.get("metadata_intake_report_file") != expected_report_path:
        raise ValueError(f"{accession}: candidate registry points to a different intake report.")

    if accession == "GSE216005":
        matrix = file_records.get("series_matrix", {}).get("metadata_extract", {})
        if matrix.get("sample_count") != 22:
            raise ValueError(
                f"GSE216005 expected 22 GEO sample records, found "
                f"{matrix.get('sample_count')}."
            )

    return {
        "accession": accession,
        "scope": report["scope"],
        "clinical_use": report["clinical_use"],
        "patient_level_endpoint_mapping": report["patient_level_endpoint_mapping"],
        "verified_file_count": len(verified_files),
        "files": verified_files,
    }


def validate_all(data_root: Path = DEFAULT_DATA_ROOT) -> dict[str, Any]:
    registry_path = data_root / "candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidates = {
        item.get("accession"): item
        for item in registry.get("candidates", [])
        if isinstance(item, dict)
    }
    results = [
        validate_one(accession, data_root, candidates)
        for accession in EXPECTED_ACCESSIONS
    ]
    return {
        "status": "PASS",
        "scope": "public_sample_metadata_only",
        "clinical_use": False,
        "cohorts": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    args = parser.parse_args()
    print(json.dumps(validate_all(args.data_root), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

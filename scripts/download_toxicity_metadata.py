#!/usr/bin/env python3
"""Acquire public sample-level metadata only for selected CAR-T toxicity cohorts.

GSE269379 is an ICANS case-enriched mechanistic dataset. GSE216005 contains
metadata for a small bone-marrow single-cell study relevant to prolonged
cytopenia. This tool downloads only reviewed small public metadata files; it
does not fetch large single-cell archives, restricted EGA data, infer event
labels, or train prediction models.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import urllib.request

from barekat_cell_therapy.core.network import open_public_https
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = ROOT / "data" / "real"

COHORTS: dict[str, dict[str, Any]] = {
    "GSE269379": {
        "use_restriction": (
            "Metadata inventory and sample mapping only. This is a case-enriched "
            "ICANS mechanistic dataset and is not suitable for ICANS event prediction."
        ),
        "files": [
            {
                "role": "sample_metadata",
                "filename": "GSE269379_metadata.csv.gz",
                "url": (
                    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE269nnn/"
                    "GSE269379/suppl/GSE269379_metadata.csv.gz"
                ),
                "max_bytes": 256 * 1024,
                "format": "csv_gzip",
                "delimiter": ",",
            },
            {
                "role": "pool_1_sample_mapping",
                "filename": "GSE269379_IIH_pool1_sample_ID.csv.gz",
                "url": (
                    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE269nnn/"
                    "GSE269379/suppl/GSE269379_IIH_pool1_sample_ID.csv.gz"
                ),
                "max_bytes": 128 * 1024,
                "format": "csv_gzip",
                "delimiter": "\t",
            },
            {
                "role": "pool_2_sample_mapping",
                "filename": "GSE269379_IIH_pool2_sample_ID.csv.gz",
                "url": (
                    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE269nnn/"
                    "GSE269379/suppl/GSE269379_IIH_pool2_sample_ID.csv.gz"
                ),
                "max_bytes": 64 * 1024,
                "format": "csv_gzip",
                "delimiter": "\t",
            },
        ],
    },
    "GSE216005": {
        "use_restriction": (
            "Public GEO Series Matrix metadata only. The study's large supplementary "
            "single-cell archives and privacy-restricted EGA data are not downloaded. "
            "The 22 sample records do not alone provide reconciled patient-level "
            "cytopenia timing, grade, treatment product or attribution."
        ),
        "files": [
            {
                "role": "series_matrix",
                "filename": "GSE216005_series_matrix.txt.gz",
                "url": (
                    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE216nnn/"
                    "GSE216005/matrix/GSE216005_series_matrix.txt.gz"
                ),
                "max_bytes": 64 * 1024,
                "format": "geo_series_matrix",
            }
        ],
    },
}
MAX_UNCOMPRESSED_BYTES = 5 * 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_acquisition_timestamp(report_path: Path, file_summaries: dict[str, Any]) -> str:
    """Preserve first-acquisition time while each source file's bytes are unchanged."""
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            old_files = previous.get("files", {})
            same_sources = all(
                old_files.get(key, {}).get("source_sha256") == summary.get("source_sha256")
                and old_files.get(key, {}).get("source_bytes") == summary.get("source_bytes")
                for key, summary in file_summaries.items()
            )
            previous_time = previous.get("acquired_at_utc")
            if same_sources and isinstance(previous_time, str) and previous_time:
                return previous_time
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return datetime.now(timezone.utc).isoformat()


def download_file(url: str, destination: Path, max_bytes: int, force: bool) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 0 and not force:
        size = destination.stat().st_size
        if size > max_bytes:
            raise ValueError(f"Existing source file exceeds its configured size limit: {destination}")
        return {
            "path": destination.name,
            "bytes": size,
            "sha256": sha256_file(destination),
            "downloaded": False,
        }

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CellForge-public-metadata-intake/1.0"},
    )
    total = 0
    try:
        with open_public_https(request, timeout=90) as response:
            with temporary.open("wb") as output:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Source download exceeded the size limit: {url}")
                    output.write(chunk)
        if total == 0:
            raise ValueError(f"Source download is empty: {url}")
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "path": destination.name,
        "bytes": total,
        "sha256": sha256_file(destination),
        "downloaded": True,
    }


def decompress_csv_gzip(
    source: Path,
    destination: Path,
    delimiter: str = ",",
) -> dict[str, Any]:
    """Preserve a gzip source and export CSV/TSV rows without rewriting values."""
    if delimiter not in {",", "\t"}:
        raise ValueError("Metadata delimiter must be comma or tab.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")
    total_bytes = 0
    try:
        with gzip.open(source, "rb") as inp, temporary.open("wb") as out:
            while True:
                chunk = inp.read(64 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UNCOMPRESSED_BYTES:
                    raise ValueError(f"Decompressed metadata exceeds size cap: {source.name}")
                out.write(chunk)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    row_count = 0
    with destination.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"CSV metadata is empty: {source.name}") from exc
        if not header:
            raise ValueError(f"CSV metadata is empty: {source.name}")
        source_header = list(header)
        normalized_header = list(header)
        normalizations: list[dict[str, Any]] = []
        if not normalized_header[0].strip():
            normalized_header[0] = "source_row_id"
            normalizations.append(
                {"index": 0, "source": source_header[0], "normalized": "source_row_id"}
            )
        if any(not item.strip() for item in normalized_header):
            raise ValueError(f"CSV metadata has an empty non-index column name: {source.name}")
        for line_num, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(
                    f"CSV metadata row {line_num} has {len(row)} columns; expected "
                    f"{len(header)} in {source.name}"
                )
            row_count += 1
    if row_count == 0:
        raise ValueError(f"CSV metadata has no data rows: {source.name}")

    return {
        "filename": destination.name,
        "bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "row_count": row_count,
        "column_count": len(header),
        "delimiter": delimiter,
        "delimiter_name": "tab" if delimiter == "\t" else "comma",
        "columns": normalized_header,
        "source_columns": source_header,
        "column_name_normalizations": normalizations,
    }


def extract_geo_series_matrix(source: Path, destination: Path) -> dict[str, Any]:
    """Export GEO !Sample_ annotations; repeated characteristic rows stay distinct."""
    fields: dict[str, list[str]] = {}
    occurrences: dict[str, int] = {}
    total_bytes = 0
    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            total_bytes += len(line.encode("utf-8"))
            if total_bytes > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("GEO Series Matrix exceeds the decompressed metadata size cap.")
            if not line.startswith("!Sample_"):
                continue
            parsed = next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))
            if len(parsed) < 2:
                continue
            base_key = parsed[0]
            occurrences[base_key] = occurrences.get(base_key, 0) + 1
            suffix = occurrences[base_key]
            key = base_key if suffix == 1 else f"{base_key}_{suffix}"
            fields[key] = parsed[1:]

    accessions = fields.get("!Sample_geo_accession")
    if not accessions:
        raise ValueError("GSE216005 Series Matrix lacks !Sample_geo_accession.")
    sample_count = len(accessions)
    mismatched = {
        key: len(values)
        for key, values in fields.items()
        if len(values) != sample_count
    }
    if mismatched:
        raise ValueError(f"Series Matrix sample annotation widths differ: {mismatched}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["geo_accession", *fields.keys()],
        )
        writer.writeheader()
        for index, accession in enumerate(accessions):
            row: dict[str, str] = {"geo_accession": accession}
            for key, values in fields.items():
                row[key] = values[index]
            writer.writerow(row)

    return {
        "filename": destination.name,
        "bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "sample_count": sample_count,
        "annotation_fields": list(fields.keys()),
        "geo_accessions": accessions,
    }


def process_cohort(accession: str, data_root: Path, force: bool = False) -> dict[str, Any]:
    config = COHORTS[accession]
    output_dir = data_root / accession
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "metadata_intake_report.json"
    files: dict[str, Any] = {}

    for spec in config["files"]:
        source_path = output_dir / spec["filename"]
        download = download_file(
            spec["url"],
            source_path,
            spec["max_bytes"],
            force=force,
        )
        if spec["format"] == "csv_gzip":
            extracted_path = output_dir / spec["filename"][:-3]
            parsed = decompress_csv_gzip(
                source_path,
                extracted_path,
                delimiter=spec.get("delimiter", ","),
            )
        elif spec["format"] == "geo_series_matrix":
            extracted_path = output_dir / "GSE216005_sample_metadata.csv"
            parsed = extract_geo_series_matrix(source_path, extracted_path)
        else:
            raise ValueError(f"Unsupported metadata source format: {spec['format']}")

        files[spec["role"]] = {
            "source_url": spec["url"],
            "source_filename": source_path.name,
            "source_bytes": download["bytes"],
            "source_sha256": download["sha256"],
            "metadata_extract": parsed,
        }

    report = {
        "schema_version": 1,
        "accession": accession,
        "source": "NCBI GEO FTP",
        "acquired_at_utc": stable_acquisition_timestamp(report_path, files),
        "files": files,
        "scope": "public_sample_metadata_only",
        "patient_level_endpoint_mapping": "NOT_PERFORMED",
        "clinical_event_label_mapping": "NOT_PERFORMED",
        "model_training": "NOT_PERFORMED",
        "external_validation": "NOT_PERFORMED",
        "clinical_use": False,
        "permitted_use": config["use_restriction"],
    }
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def update_candidate_registry(data_root: Path, reports: list[dict[str, Any]]) -> None:
    root = ROOT.resolve()
    try:
        relative_root = data_root.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Registry update requires --data-root inside the repository; "
            "use --no-update-registry for an external destination."
        ) from exc

    registry_path = root / "data" / "real" / "candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    by_accession = {
        item.get("accession"): item for item in registry.get("candidates", [])
    }

    for report in reports:
        candidate = by_accession[report["accession"]]
        folder = relative_root / report["accession"]
        downloaded_assets: list[dict[str, Any]] = []
        for role, record in report["files"].items():
            downloaded_assets.append(
                {
                    "role": role,
                    "file": (folder / record["source_filename"]).as_posix(),
                    "source_url": record["source_url"],
                    "bytes": record["source_bytes"],
                    "sha256": record["source_sha256"],
                    "format": "source_gzip",
                }
            )
            extracted = record["metadata_extract"]
            downloaded_assets.append(
                {
                    "role": role + "_csv_extract",
                    "file": (folder / extracted["filename"]).as_posix(),
                    "bytes": extracted["bytes"],
                    "sha256": extracted["sha256"],
                    "format": "csv",
                    "record_count": extracted.get("row_count", extracted.get("sample_count")),
                    "columns": extracted.get("columns", extracted.get("annotation_fields")),
                    **(
                        {"delimiter": extracted["delimiter_name"]}
                        if extracted.get("delimiter_name")
                        else {}
                    ),
                }
            )
        report_rel = (folder / "metadata_intake_report.json").as_posix()
        report_file = data_root / report["accession"] / "metadata_intake_report.json"
        downloaded_assets.append(
            {
                "role": "metadata_intake_report",
                "file": report_rel,
                "bytes": report_file.stat().st_size,
                "sha256": sha256_file(report_file),
                "format": "json",
            }
        )
        candidate["metadata_in_repository"] = True
        candidate["metadata_intake_report_file"] = report_rel
        candidate["metadata_files"] = downloaded_assets
        candidate["metadata_sample_mapping_review"] = "PENDING"
        candidate["status"] = (
            "public_metadata_ingested_patient_mapping_pending_mechanistic_only"
            if report["accession"] == "GSE269379"
            else "public_series_metadata_ingested_endpoint_mapping_pending_mechanistic_only"
        )
        candidate["quality_gates"] = [
            gate
            for gate in candidate.get("quality_gates", [])
            if "none of these binary files is staged" not in gate.lower()
            and "small Series Matrix file is not a substitute" not in gate.lower()
        ]
        note = (
            "Only small public sample metadata and sample-ID mapping files are staged "
            "with source hashes. Patient-to-sample reconciliation and clinical endpoint "
            "mapping remain pending; no raw single-cell matrix or prediction data were added."
        )
        if note not in candidate["quality_gates"]:
            candidate["quality_gates"].append(note)

    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accession", choices=sorted(COHORTS), action="append")
    parser.add_argument("--data-root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-update-registry", action="store_true")
    args = parser.parse_args()
    accessions = args.accession or sorted(COHORTS)
    reports = [
        process_cohort(accession, args.data_root, force=args.force)
        for accession in accessions
    ]
    if not args.no_update_registry:
        update_candidate_registry(args.data_root, reports)
    print(json.dumps(reports, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

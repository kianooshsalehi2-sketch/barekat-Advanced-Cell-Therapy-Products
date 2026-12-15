#!/usr/bin/env python3
"""Download and integrity-check the public GSE200296 CD22 CAR-T CRS cohort.

The intake preserves NanoString RCC files and GEO annotations verbatim. It
does not infer labels, rebalance samples, train a model, or claim clinical
predictive validity. The source cohort is severely imbalanced (40 CRS / 3
no-CRS in the publication) and is suitable only for exploratory analysis.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import tarfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "real" / "GSE200296"
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024
MAX_MATRIX_BYTES = 2 * 1024 * 1024
MAX_RCC_GZIP_BYTES = 100 * 1024
MAX_RCC_UNCOMPRESSED_BYTES = 2 * 1024 * 1024

FILES = {
    "raw_archive": {
        "filename": "GSE200296_RAW.tar",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE200nnn/"
            "GSE200296/suppl/GSE200296_RAW.tar"
        ),
        "max_bytes": MAX_ARCHIVE_BYTES,
    },
    "series_matrix": {
        "filename": "GSE200296_series_matrix.txt.gz",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE200nnn/"
            "GSE200296/matrix/GSE200296_series_matrix.txt.gz"
        ),
        "max_bytes": MAX_MATRIX_BYTES,
    },
}
RCC_NAME = re.compile(r"^(GSM[0-9]+).*\.RCC\.gz$", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(
    url: str,
    destination: Path,
    max_bytes: int,
    force: bool = False,
) -> dict[str, Any]:
    """Download a fixed, reviewed GEO URL atomically with a hard size cap."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 0 and not force:
        size = destination.stat().st_size
        if size > max_bytes:
            raise ValueError(f"Existing file exceeds size limit: {destination}")
        return {
            "path": str(destination),
            "bytes": size,
            "sha256": sha256_file(destination),
            "downloaded": False,
        }

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CellForge-real-data-intake/1.0"},
    )
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            with temporary.open("wb") as output:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Download exceeded the size limit: {url}")
                    output.write(chunk)
        if total == 0:
            raise ValueError(f"Downloaded an empty file: {url}")
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "path": str(destination),
        "bytes": total,
        "sha256": sha256_file(destination),
        "downloaded": True,
    }


def read_series_matrix(path: Path) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """Read GEO sample annotations while preserving repeated characteristics."""
    fields: dict[str, list[str]] = {}
    occurrences: dict[str, int] = {}

    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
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
        raise ValueError("GSE200296 series matrix lacks !Sample_geo_accession.")
    sample_count = len(accessions)
    mismatched = {
        key: len(values)
        for key, values in fields.items()
        if len(values) != sample_count
    }
    if mismatched:
        raise ValueError(f"Inconsistent series-matrix annotation widths: {mismatched}")

    records: list[dict[str, str]] = []
    for index, accession in enumerate(accessions):
        record = {"geo_accession": accession}
        for key, values in fields.items():
            record[key] = values[index]
        records.append(record)

    annotation_fields = [key for key in fields if key != "!Sample_geo_accession"]
    return accessions, records, annotation_fields


def write_metadata_csv(
    records: list[dict[str, str]],
    annotation_fields: list[str],
    destination: Path,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["geo_accession", *annotation_fields]
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def validate_gzip_payload(path: Path) -> int:
    """Read the entire RCC gzip stream to validate CRC and decompressed size."""
    total = 0
    with gzip.open(path, "rb") as handle:
        while True:
            chunk = handle.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_RCC_UNCOMPRESSED_BYTES:
                raise ValueError(f"RCC decompressed payload is unexpectedly large: {path}")
    if total == 0:
        raise ValueError(f"RCC gzip payload is empty: {path}")
    return total


def extract_rcc_archive(archive_path: Path, output_dir: Path) -> list[dict[str, Any]]:
    """Extract only flat, allow-listed GSM*.RCC.gz members without tar.extractall."""
    rcc_dir = output_dir / "rcc"
    rcc_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[dict[str, Any]] = []
    seen_accessions: set[str] = set()

    with tarfile.open(archive_path, mode="r:") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            member_path = PurePosixPath(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"Unsafe archive member path: {member.name}")
            match = RCC_NAME.fullmatch(member_path.name)
            if not match:
                continue
            if member.size <= 0 or member.size > MAX_RCC_GZIP_BYTES:
                raise ValueError(f"Unexpected RCC file size for {member.name}: {member.size}")

            accession = match.group(1).upper()
            if accession in seen_accessions:
                raise ValueError(f"Duplicate RCC sample accession: {accession}")
            seen_accessions.add(accession)

            source = archive.extractfile(member)
            if source is None:
                raise ValueError(f"Unable to read RCC archive member: {member.name}")
            payload = source.read(MAX_RCC_GZIP_BYTES + 1)
            if len(payload) != member.size or len(payload) > MAX_RCC_GZIP_BYTES:
                raise ValueError(f"Truncated or oversized RCC member: {member.name}")

            destination = rcc_dir / member_path.name
            temporary = destination.with_suffix(destination.suffix + ".part")
            temporary.write_bytes(payload)
            os.replace(temporary, destination)
            uncompressed_bytes = validate_gzip_payload(destination)

            extracted.append(
                {
                    "geo_accession": accession,
                    "filename": destination.name,
                    "path": destination.relative_to(output_dir).as_posix(),
                    "bytes": destination.stat().st_size,
                    "uncompressed_bytes": uncompressed_bytes,
                    "sha256": sha256_file(destination),
                }
            )

    if not extracted:
        raise ValueError("GSE200296 archive contained no allow-listed RCC gzip files.")
    return sorted(extracted, key=lambda row: row["geo_accession"])


def extract_raw_crs_annotations(records: list[dict[str, str]]) -> dict[str, list[str]]:
    """Collect raw CRS-related metadata strings without converting them to labels."""
    result: dict[str, list[str]] = {}
    for record in records:
        raw = [
            value
            for key, value in record.items()
            if key.startswith("!Sample_characteristics_ch1")
            and re.search(r"\bCRS\b|cytokine release", value, re.IGNORECASE)
        ]
        if raw:
            result[record["geo_accession"]] = raw
    return result


def update_candidate_registry(
    output_dir: Path,
    report_path: Path,
    report: dict[str, Any],
    sample_metadata_path: Path,
) -> None:
    """Record the verified intake while retaining strict non-clinical restrictions."""
    root = ROOT.resolve()
    try:
        relative_output = output_dir.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Registry updates require --output-dir inside the repository; "
            "use --no-update-registry for an external destination."
        ) from exc

    registry_path = root / "data" / "real" / "candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        item for item in registry["candidates"] if item.get("accession") == "GSE200296"
    )

    assets: list[dict[str, Any]] = []
    for key in ("raw_archive", "series_matrix"):
        spec = FILES[key]
        path = output_dir / spec["filename"]
        assets.append(
            {
                "role": key,
                "file": (relative_output / spec["filename"]).as_posix(),
                "source_url": spec["url"],
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    for sample in report["rcc_files"]:
        path = output_dir / sample["path"]
        assets.append(
            {
                "role": "nanostring_rcc_sample",
                "file": (relative_output / sample["path"]).as_posix(),
                "geo_accession": sample["geo_accession"],
                "bytes": path.stat().st_size,
                "sha256": sample["sha256"],
            }
        )
    metadata_rel = (relative_output / sample_metadata_path.name).as_posix()
    assets.append(
        {
            "role": "sample_metadata",
            "file": metadata_rel,
            "bytes": sample_metadata_path.stat().st_size,
            "sha256": sha256_file(sample_metadata_path),
        }
    )

    candidate["data_in_repository"] = True
    candidate["status"] = "downloaded_integrity_verified_endpoint_review_pending"
    candidate["downloaded_files"] = assets
    candidate["intake_report_file"] = (
        relative_output / report_path.name
    ).as_posix()
    candidate["observed_rcc_sample_count"] = report["rcc_sample_count"]
    candidate["series_matrix_sample_count"] = report["series_matrix_sample_count"]
    candidate["rcc_series_sample_id_exact_set_match"] = report["integrity"][
        "rcc_series_sample_id_exact_set_match"
    ]
    candidate["crs_annotation_values_observed"] = report["crs_annotation_values_observed"]
    candidate["permitted_use"] = (
        "Exploratory NanoString product-expression analysis only. The published "
        "40 CRS / 3 no-CRS imbalance is inadequate for a stand-alone clinical "
        "occurrence predictor; no clinical-use or predictive-validity claim."
    )

    gate_note = (
        "Public RCC files and GEO annotations were downloaded and SHA-256 checked. "
        "Preserve raw CRS annotation strings; patient-level label mapping, product "
        "metadata reconciliation and independent validation remain required."
    )
    if gate_note not in candidate["quality_gates"]:
        candidate["quality_gates"].append(gate_note)

    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true", help="Re-download existing assets.")
    parser.add_argument(
        "--no-update-registry",
        action="store_true",
        help="Do not update the in-repository candidate registry.",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    downloaded: dict[str, Any] = {}
    for key, entry in FILES.items():
        downloaded[key] = download_file(
            entry["url"],
            args.output_dir / entry["filename"],
            entry["max_bytes"],
            force=args.force,
        )

    series_path = args.output_dir / FILES["series_matrix"]["filename"]
    sample_ids, records, annotation_fields = read_series_matrix(series_path)
    sample_metadata_path = args.output_dir / "GSE200296_sample_metadata.csv"
    write_metadata_csv(records, annotation_fields, sample_metadata_path)

    archive_path = args.output_dir / FILES["raw_archive"]["filename"]
    rcc_files = extract_rcc_archive(archive_path, args.output_dir)
    rcc_ids = {row["geo_accession"] for row in rcc_files}
    series_ids = {value.upper() for value in sample_ids}
    if rcc_ids != series_ids:
        missing_rcc = sorted(series_ids - rcc_ids)
        missing_metadata = sorted(rcc_ids - series_ids)
        raise ValueError(
            "RCC and GEO series-matrix sample IDs do not match. "
            f"Missing RCC files={missing_rcc}; missing metadata={missing_metadata}"
        )

    raw_annotations = extract_raw_crs_annotations(records)
    annotation_values = sorted(
        {
            value
            for sample_values in raw_annotations.values()
            for value in sample_values
        }
    )
    report = {
        "schema_version": 1,
        "accession": "GSE200296",
        "source": "NCBI GEO FTP",
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": downloaded,
        "rcc_sample_count": len(rcc_files),
        "series_matrix_sample_count": len(sample_ids),
        "rcc_files": rcc_files,
        "integrity": {
            "tar_readable": True,
            "rcc_gzip_crc_valid": True,
            "rcc_series_sample_id_exact_set_match": True,
            "rcc_sample_ids_unique": len(rcc_ids) == len(rcc_files),
        },
        "crs_annotation_sample_count": len(raw_annotations),
        "crs_annotation_values_observed": annotation_values,
        "published_class_balance": {"CRS": 40, "no_CRS": 3},
        "label_mapping": "NOT_PERFORMED",
        "model_training": "NOT_PERFORMED",
        "external_validation": "NOT_PERFORMED",
        "clinical_use": False,
        "use_restriction": (
            "Exploratory research only. Preserve original sample annotations. "
            "The publication reports 40 CRS and 3 no-CRS samples; do not train a "
            "stand-alone clinical predictor from this severely imbalanced cohort."
        ),
    }
    report["sample_metadata_file"] = {
        "path": str(sample_metadata_path),
        "bytes": sample_metadata_path.stat().st_size,
        "sha256": sha256_file(sample_metadata_path),
    }

    report_path = args.output_dir / "download_metadata.json"
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if not args.no_update_registry:
        update_candidate_registry(
            args.output_dir,
            report_path,
            report,
            sample_metadata_path,
        )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

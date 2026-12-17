#!/usr/bin/env python3
"""Download, parse and integrity-check the public GSE200296 NanoString CRS cohort.

The intake preserves the original RCC files and GEO annotations, and also
creates an unnormalized raw-count matrix. It does not infer clinical labels,
rebalance samples, train a model, or claim predictive validity. The source
cohort is severely imbalanced (40 CRS / 3 no-CRS) and is suitable only for
exploratory research.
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

from barekat_cell_therapy.core.network import open_public_https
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
RCC_REQUIRED_COLUMNS = ("CodeClass", "Name", "Accession", "Count")
RCC_ATTRIBUTE_KEYS = (
    "ID",
    "GeneRLF",
    "Date",
    "CartridgeID",
    "Lane",
    "LaneNumber",
    "FovCount",
    "FovCounted",
    "BindingDensity",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_acquisition_timestamp(report_path: Path, downloaded: dict[str, Any]) -> str:
    """Keep provenance timestamps stable when the same hashed source files are rechecked."""
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            previous_files = previous.get("files", {})
            same_sources = all(
                previous_files.get(key, {}).get("sha256") == value.get("sha256")
                and previous_files.get(key, {}).get("bytes") == value.get("bytes")
                for key, value in downloaded.items()
            )
            previous_timestamp = previous.get("acquired_at_utc")
            if same_sources and isinstance(previous_timestamp, str) and previous_timestamp:
                return previous_timestamp
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return datetime.now(timezone.utc).isoformat()


def stable_source_file_summary(downloaded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Exclude the per-run downloaded flag so unchanged source provenance stays stable."""
    return {
        key: {field: value for field, value in item.items() if field != "downloaded"}
        for key, item in downloaded.items()
    }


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
            "path": destination.name,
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
        with open_public_https(request, timeout=90) as response:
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
        "path": destination.name,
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


def _normalized_header(header: list[str]) -> dict[str, int]:
    return {name.strip().lower(): index for index, name in enumerate(header)}


def parse_rcc_counts(
    path: Path,
    geo_accession: str,
) -> dict[str, Any]:
    """Parse one NanoString RCC Code_Summary block without modifying raw counts.

    NanoString RCC files expose a Code_Summary CSV with CodeClass, Name,
    Accession and Count columns. Sample identity in the RCC ID attribute is
    retained separately from the GEO GSM accession derived from the archive
    filename. Counts are returned unnormalized as non-negative integers.
    """
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        lines = handle.read().splitlines()

    sample_id = ""
    attributes: dict[str, str] = {}
    for line in lines:
        if not line or "," not in line:
            continue
        row = next(csv.reader([line]))
        if len(row) < 2:
            continue
        key = row[0].strip()
        if key in RCC_ATTRIBUTE_KEYS:
            attributes[key] = row[1].strip()
        if key == "ID" and not sample_id:
            candidate = row[1].strip()
            if candidate and not candidate.isdigit():
                sample_id = candidate

    try:
        start = lines.index("<Code_Summary>") + 1
        end = lines.index("</Code_Summary>")
    except ValueError as exc:
        raise ValueError(f"RCC file is missing a Code_Summary block: {path.name}") from exc
    if end <= start:
        raise ValueError(f"RCC Code_Summary block is empty: {path.name}")

    table = list(csv.reader(lines[start:end]))
    if not table:
        raise ValueError(f"RCC Code_Summary table is empty: {path.name}")
    positions = _normalized_header(table[0])
    missing = [key for key in RCC_REQUIRED_COLUMNS if key.lower() not in positions]
    if missing:
        raise ValueError(
            f"RCC Code_Summary header missing {missing} in {path.name}: {table[0]}"
        )

    feature_rows: list[tuple[str, str, str, int]] = []
    seen_features: set[tuple[str, str, str]] = set()
    for row_number, row in enumerate(table[1:], start=start + 2):
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) != len(table[0]):
            raise ValueError(
                f"RCC row {row_number} has {len(row)} cells; expected {len(table[0])}: "
                f"{path.name}"
            )
        code_class = row[positions["codeclass"]].strip()
        name = row[positions["name"]].strip()
        accession = row[positions["accession"]].strip()
        raw_count = row[positions["count"]].strip()
        # Control probes may legitimately have no gene accession; retain the
        # empty value as part of the feature key rather than dropping the probe.
        if not code_class or not name:
            raise ValueError(f"RCC row {row_number} has an empty code class or probe name: {path.name}")
        try:
            count = int(raw_count)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"RCC row {row_number} has a non-integer count {raw_count!r}: {path.name}"
            ) from exc
        if count < 0:
            raise ValueError(f"RCC row {row_number} has a negative count: {path.name}")
        feature = (code_class, name, accession)
        if feature in seen_features:
            raise ValueError(f"RCC has a duplicate feature key {feature}: {path.name}")
        seen_features.add(feature)
        feature_rows.append((*feature, count))

    if not feature_rows:
        raise ValueError(f"RCC Code_Summary has no count rows: {path.name}")
    return {
        "geo_accession": geo_accession,
        "sample_id": sample_id or geo_accession,
        "attributes": attributes,
        "features": feature_rows,
    }


def build_counts_matrix(
    rcc_records: list[dict[str, Any]],
    output_path: Path,
) -> dict[str, Any]:
    """Write a raw-count matrix and fail closed on inconsistent probe panels."""
    if not rcc_records:
        raise ValueError("No parsed RCC records were provided.")
    sample_ids = [record["geo_accession"] for record in rcc_records]
    if len(sample_ids) != len(set(sample_ids)):
        raise ValueError("Duplicate GEO sample IDs in parsed RCC records.")

    first_features = rcc_records[0]["features"]
    feature_keys = [(row[0], row[1], row[2]) for row in first_features]
    expected = set(feature_keys)
    if len(expected) != len(feature_keys):
        raise ValueError("First RCC contains duplicate feature keys.")

    maps: list[dict[tuple[str, str, str], int]] = []
    for record in rcc_records:
        feature_map = {
            (row[0], row[1], row[2]): row[3]
            for row in record["features"]
        }
        observed = set(feature_map)
        if observed != expected:
            missing = sorted(expected - observed)[:5]
            extra = sorted(observed - expected)[:5]
            raise ValueError(
                f"RCC probe panel mismatch for {record['geo_accession']}; "
                f"missing={missing}; extra={extra}"
            )
        maps.append(feature_map)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(output_path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["CodeClass", "Name", "Accession", *sample_ids])
        for feature in feature_keys:
            writer.writerow(
                [*feature, *(feature_map[feature] for feature_map in maps)]
            )

    return {
        "path": output_path.name,
        "format": "gzip_csv_raw_counts",
        "sample_count": len(sample_ids),
        "feature_count": len(feature_keys),
        "sample_geo_accessions": sample_ids,
        "bytes": output_path.stat().st_size,
        "sha256": sha256_file(output_path),
        "normalization": "NOT_PERFORMED",
        "probe_panel_consistency": "PASS",
    }


def write_rcc_attributes(
    rcc_records: list[dict[str, Any]],
    output_path: Path,
) -> None:
    """Export instrument/sample attributes while keeping GEO sample IDs explicit."""
    keys = sorted(
        {
            key
            for record in rcc_records
            for key in record["attributes"]
        }
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        fieldnames = ["geo_accession", "rcc_sample_id", *keys]
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for record in rcc_records:
            row = {
                "geo_accession": record["geo_accession"],
                "rcc_sample_id": record["sample_id"],
                **record["attributes"],
            }
            writer.writerow(row)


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
    attributes_path: Path,
    counts_matrix_info: dict[str, Any],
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
    assets.extend(
        [
            {
                "role": "sample_metadata",
                "file": (relative_output / sample_metadata_path.name).as_posix(),
                "bytes": sample_metadata_path.stat().st_size,
                "sha256": sha256_file(sample_metadata_path),
            },
            {
                "role": "rcc_attributes",
                "file": (relative_output / attributes_path.name).as_posix(),
                "bytes": attributes_path.stat().st_size,
                "sha256": sha256_file(attributes_path),
            },
            {
                "role": "raw_counts_matrix",
                "file": (relative_output / Path(counts_matrix_info["path"]).name).as_posix(),
                "bytes": counts_matrix_info["bytes"],
                "sha256": counts_matrix_info["sha256"],
                "sample_count": counts_matrix_info["sample_count"],
                "feature_count": counts_matrix_info["feature_count"],
            },
        ]
    )

    candidate["data_in_repository"] = True
    candidate["status"] = "downloaded_raw_counts_and_metadata_integrity_verified_endpoint_review_pending"
    candidate["downloaded_files"] = assets
    candidate["intake_report_file"] = (
        relative_output / report_path.name
    ).as_posix()
    candidate["observed_rcc_sample_count"] = report["rcc_sample_count"]
    candidate["series_matrix_sample_count"] = report["series_matrix_sample_count"]
    candidate["rcc_series_sample_id_exact_set_match"] = report["integrity"][
        "rcc_series_sample_id_exact_set_match"
    ]
    candidate["raw_counts_feature_count"] = counts_matrix_info["feature_count"]
    candidate["raw_counts_normalization"] = "NOT_PERFORMED"
    candidate["crs_annotation_values_observed"] = report["crs_annotation_values_observed"]
    candidate["permitted_use"] = (
        "Exploratory NanoString product-expression analysis only. The published "
        "40 CRS / 3 no-CRS imbalance is inadequate for a stand-alone clinical "
        "occurrence predictor; no clinical-use or predictive-validity claim."
    )

    candidate["quality_gates"] = [
        item
        for item in candidate["quality_gates"]
        if not item.startswith("Retrieve and hash all 43 RCC files")
        and not item.startswith("Official GEO FTP filelist exposes 43")
        and not item.startswith("No cohort files are confirmed as staged")
    ]
    gate_note = (
        "Public RCC files, raw-count matrix and GEO annotations were downloaded "
        "and SHA-256 checked. Counts are unnormalized. Preserve raw CRS annotation "
        "strings; patient-level label mapping, product metadata reconciliation and "
        "independent validation remain required."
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

    rcc_records = [
        parse_rcc_counts(
            args.output_dir / sample["path"],
            geo_accession=sample["geo_accession"],
        )
        for sample in rcc_files
    ]
    matrix_path = args.output_dir / "GSE200296_counts_matrix.csv.gz"
    counts_matrix_info = build_counts_matrix(rcc_records, matrix_path)
    attributes_path = args.output_dir / "GSE200296_rcc_attributes.csv"
    write_rcc_attributes(rcc_records, attributes_path)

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
        "acquired_at_utc": stable_acquisition_timestamp(
            args.output_dir / "download_metadata.json", downloaded
        ),
        "files": stable_source_file_summary(downloaded),
        "rcc_sample_count": len(rcc_files),
        "series_matrix_sample_count": len(sample_ids),
        "rcc_files": rcc_files,
        "raw_counts_matrix": counts_matrix_info,
        "rcc_attributes_file": {
            "path": attributes_path.name,
            "bytes": attributes_path.stat().st_size,
            "sha256": sha256_file(attributes_path),
        },
        "integrity": {
            "tar_readable": True,
            "rcc_gzip_crc_valid": True,
            "rcc_series_sample_id_exact_set_match": True,
            "rcc_sample_ids_unique": len(rcc_ids) == len(rcc_files),
            "rcc_probe_panel_consistency": "PASS",
            "raw_counts_nonnegative_integer": True,
        },
        "crs_annotation_sample_count": len(raw_annotations),
        "crs_annotation_values_observed": annotation_values,
        "published_class_balance": {"CRS": 40, "no_CRS": 3},
        "label_mapping": "NOT_PERFORMED",
        "normalization": "NOT_PERFORMED",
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
        "path": sample_metadata_path.name,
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
            attributes_path,
            counts_matrix_info,
        )
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Download and integrity-check the public processed GSE325315 cfRNA cohort.

The downloader is intentionally allow-listed: it only retrieves the two
NCBI GEO files reviewed for CellForge. It does not fetch arbitrary URLs.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "real" / "GSE325315"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024

GSE325315_FILES = {
    "counts_matrix": {
        "filename": "GSE325315_counts_raw_cart_paper.csv.gz",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE325nnn/GSE325315/"
            "suppl/GSE325315_counts_raw_cart_paper.csv.gz"
        ),
        "max_bytes": 10 * 1024 * 1024,
    },
    "series_matrix": {
        "filename": "GSE325315_series_matrix.txt.gz",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE325nnn/GSE325315/"
            "matrix/GSE325315_series_matrix.txt.gz"
        ),
        "max_bytes": 2 * 1024 * 1024,
    },
}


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
    """Download a single allow-listed GEO asset atomically and compute its hash."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 0 and not force:
        return {
            "path": str(destination),
            "bytes": destination.stat().st_size,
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
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > min(max_bytes, MAX_DOWNLOAD_BYTES):
                        raise ValueError(f"Download exceeded the configured size limit: {url}")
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


def inspect_count_matrix(path: Path) -> dict[str, Any]:
    """Stream-check the compressed CSV matrix without loading it into memory."""
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError("The GSE325315 count matrix is empty.") from exc

        if len(header) < 3:
            raise ValueError("Expected a feature column and at least two sample columns.")
        sample_ids = [str(value).strip() for value in header[1:]]
        if any(not value for value in sample_ids):
            raise ValueError("The count matrix contains an empty sample column name.")
        if len(sample_ids) != len(set(sample_ids)):
            raise ValueError("The count matrix contains duplicate sample column names.")

        row_count = 0
        inconsistent_rows = 0
        invalid_count_cells = 0
        for row in reader:
            if not row:
                continue
            row_count += 1
            if len(row) != len(header):
                inconsistent_rows += 1
                continue
            for value in row[1:]:
                try:
                    numeric_value = float(value)
                except (TypeError, ValueError):
                    invalid_count_cells += 1
                    continue
                if not math.isfinite(numeric_value) or numeric_value < 0:
                    invalid_count_cells += 1

    if row_count == 0:
        raise ValueError("The GSE325315 matrix contains no feature rows.")
    if inconsistent_rows:
        raise ValueError(
            f"The count matrix has {inconsistent_rows} rows with inconsistent column counts."
        )
    if invalid_count_cells:
        raise ValueError(
            f"The count matrix contains {invalid_count_cells} missing, non-numeric or negative cells."
        )

    return {
        "feature_id_column": str(header[0]).strip(),
        "sample_count": len(sample_ids),
        "feature_row_count": row_count,
        "sample_ids": sample_ids,
        "column_count": len(header),
        "row_width_consistent": True,
    }


def extract_series_sample_metadata(
    series_matrix_path: Path,
    output_csv: Path,
) -> dict[str, Any]:
    """Extract sample-level GEO annotations from a compressed series matrix."""
    fields: dict[str, list[str]] = {}
    occurrences: dict[str, int] = {}

    with gzip.open(series_matrix_path, "rt", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            if not line.startswith("!Sample_"):
                continue
            parsed = next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))
            if len(parsed) < 2:
                continue
            base_key = parsed[0]
            occurrences[base_key] = occurrences.get(base_key, 0) + 1
            key = (
                base_key
                if occurrences[base_key] == 1
                else f"{base_key}_{occurrences[base_key]}"
            )
            fields[key] = parsed[1:]

    sample_accessions = fields.get("!Sample_geo_accession")
    if not sample_accessions:
        raise ValueError("Series matrix has no !Sample_geo_accession row.")
    sample_count = len(sample_accessions)

    usable_fields = {
        key: values for key, values in fields.items() if len(values) == sample_count
    }
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["geo_accession", *usable_fields.keys()],
            extrasaction="ignore",
        )
        writer.writeheader()
        for index, accession in enumerate(sample_accessions):
            record: dict[str, str] = {"geo_accession": accession}
            for key, values in usable_fields.items():
                record[key] = values[index]
            writer.writerow(record)

    return {
        "sample_count": sample_count,
        "sample_ids": sample_accessions,
        "metadata_fields": list(usable_fields.keys()),
        "metadata_csv": str(output_csv),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true", help="Re-download existing files.")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    downloaded: dict[str, Any] = {}
    for key, entry in GSE325315_FILES.items():
        target = args.output_dir / entry["filename"]
        downloaded[key] = download_file(
            entry["url"],
            target,
            max_bytes=entry["max_bytes"],
            force=args.force,
        )

    count_info = inspect_count_matrix(
        args.output_dir / GSE325315_FILES["counts_matrix"]["filename"]
    )
    metadata_info = extract_series_sample_metadata(
        args.output_dir / GSE325315_FILES["series_matrix"]["filename"],
        args.output_dir / "GSE325315_sample_metadata.csv",
    )

    if count_info["sample_count"] != metadata_info["sample_count"]:
        raise ValueError(
            "Count-matrix sample columns do not match GEO series-matrix sample records: "
            f"{count_info['sample_count']} != {metadata_info['sample_count']}"
        )
    matrix_ids = set(count_info["sample_ids"])
    series_ids = set(metadata_info["sample_ids"])
    id_overlap = len(matrix_ids.intersection(series_ids))

    report = {
        "schema_version": 1,
        "accession": "GSE325315",
        "source": "NCBI GEO FTP",
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": downloaded,
        "matrix": {
            key: value for key, value in count_info.items() if key != "sample_ids"
        },
        "series_metadata": {
            key: value for key, value in metadata_info.items() if key != "sample_ids"
        },
        "integrity": {
            "gzip_readable": True,
            "row_width_consistent": count_info["row_width_consistent"],
            "matrix_series_sample_count_match": True,
            "matrix_series_sample_id_overlap_count": id_overlap,
            "matrix_series_sample_id_exact_set_match": matrix_ids == series_ids,
            "sample_name_mapping_review_required": matrix_ids != series_ids,
        },
        "use_restriction": (
            "Research data only. This intake check does not train a model, "
            "establish endpoint validity, or authorize clinical use."
        ),
    }
    report_path = args.output_dir / "download_metadata.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

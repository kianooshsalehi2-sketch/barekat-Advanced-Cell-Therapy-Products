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



def update_provenance_files(
    output_dir: Path,
    report_path: Path,
    report: dict[str, Any],
    sample_metadata_path: Path,
) -> None:
    """Register every downloaded GSE325315 asset in the repository manifests."""
    root = ROOT.resolve()
    try:
        relative_output = output_dir.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Manifest updates require --output-dir to be inside the repository. "
            "Use --no-update-manifest for an external output directory."
        ) from exc

    manifest_path = root / "data" / "real" / "manifest.json"
    registry_path = root / "data" / "real" / "candidate_studies.json"
    if not manifest_path.is_file() or not registry_path.is_file():
        raise FileNotFoundError("Real-data manifest or candidate registry is missing.")

    file_specs = [
        (
            "counts_matrix",
            GSE325315_FILES["counts_matrix"]["filename"],
            GSE325315_FILES["counts_matrix"]["url"],
            "gzip_csv_matrix",
        ),
        (
            "series_matrix",
            GSE325315_FILES["series_matrix"]["filename"],
            GSE325315_FILES["series_matrix"]["url"],
            "gzip_text",
        ),
        ("sample_metadata", sample_metadata_path.name, None, "csv"),
        ("download_report", report_path.name, None, "json"),
    ]
    assets: list[dict[str, Any]] = []
    for role, filename, source_url, file_format in file_specs:
        asset_path = output_dir / filename
        if not asset_path.is_file():
            raise FileNotFoundError(f"Expected intake asset is missing: {asset_path}")
        asset: dict[str, Any] = {
            "role": role,
            "file": (relative_output / filename).as_posix(),
            "format": file_format,
            "bytes": asset_path.stat().st_size,
            "sha256": sha256_file(asset_path),
        }
        if source_url:
            asset["source_url"] = source_url
        if role == "counts_matrix":
            asset["sample_count"] = report["matrix"]["sample_count"]
            asset["feature_row_count"] = report["matrix"]["feature_row_count"]
            asset["column_count"] = report["matrix"]["column_count"]
        elif role == "sample_metadata":
            asset["records_in_file"] = report["series_metadata"]["sample_count"]
            asset["columns"] = len(report["series_metadata"]["metadata_fields"]) + 1
        assets.append(asset)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    dataset = {
        "id": "GSE325315",
        "accession": "GSE325315",
        "study_title": (
            "Cell-free RNA signatures derived from the tumor microenvironment "
            "predict outcomes of CAR T therapy in large B cell lymphoma"
        ),
        "publication_doi": "10.1016/j.xcrm.2026.103176",
        "geo_url": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE325315",
        "study_reported_patient_count": 91,
        "cohort_counts": {"cohort_1": 28, "cohort_2": 28, "cohort_3": 35},
        "assay": "Pre-treatment plasma cell-free RNA sequencing",
        "endpoint": (
            "One-year PET response, with latest available follow-up for patients "
            "with less than one year of follow-up"
        ),
        "files": assets,
        "matrix_sample_count": report["matrix"]["sample_count"],
        "series_matrix_sample_count": report["series_metadata"]["sample_count"],
        "matrix_series_sample_id_overlap_count": (
            report["integrity"]["matrix_series_sample_id_overlap_count"]
        ),
        "matrix_series_sample_id_exact_set_match": (
            report["integrity"]["matrix_series_sample_id_exact_set_match"]
        ),
        "status": "downloaded_integrity_verified_endpoint_harmonization_pending",
        "permitted_use": (
            "Research analysis only. Patient-level endpoint mapping and cohort "
            "reconciliation are required before model training."
        ),
        "quality_flags": [
            "The paper reports 91 patients across three cohorts (28, 28 and 35); confirm that GEO sample records map one-to-one to patients.",
            "Cohort 1 was sampled near leukapheresis; Cohorts 2 and 3 were sampled before lymphodepletion. Preserve collection timepoint as a covariate.",
            "Cohort 3 is the independent validation cohort in the publication's transcript differential-abundance analysis; keep it locked from discovery and tuning.",
            "The matrix header and Series Matrix sample identifiers require a patient/sample join review if exact identifiers do not match.",
            "Count-matrix integrity does not by itself establish outcome-label correctness or clinical predictive validity."
        ],
    }
    manifest["datasets"] = [
        item for item in manifest.get("datasets", []) if item.get("id") != "GSE325315"
    ] + [dataset]
    manifest["last_updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        item for item in registry["candidates"] if item.get("accession") == "GSE325315"
    )
    candidate["data_in_repository"] = True
    candidate["status"] = "downloaded_integrity_verified_endpoint_harmonization_pending"
    candidate["downloaded_files"] = assets
    candidate["matrix_sample_count"] = report["matrix"]["sample_count"]
    candidate["series_matrix_sample_count"] = report["series_metadata"]["sample_count"]
    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true", help="Re-download existing files.")
    parser.add_argument(
        "--no-update-manifest",
        action="store_true",
        help="Do not update repository manifests (required for output outside the repository).",
    )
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
    sample_metadata_path = args.output_dir / "GSE325315_sample_metadata.csv"
    report["sample_metadata_file"] = {
        "path": str(sample_metadata_path),
        "bytes": sample_metadata_path.stat().st_size,
        "sha256": sha256_file(sample_metadata_path),
    }
    report_path = args.output_dir / "download_metadata.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\\n", encoding="utf-8")

    if not args.no_update_manifest:
        update_provenance_files(args.output_dir, report_path, report, sample_metadata_path)

    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

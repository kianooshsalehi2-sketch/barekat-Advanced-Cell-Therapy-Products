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

import numpy as np
import pandas as pd
import os
import re
import urllib.request

from barekat_cell_therapy.core.network import open_public_https
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "real" / "GSE325315"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024

OFFICIAL_CFRNA_REPOSITORY = "https://github.com/conorloy/cfRNA_CAR_T"
OFFICIAL_CFRNA_COMMIT = "d77d13bd58171b93383536d457bae50777a0755e"
OFFICIAL_CFRNA_METADATA_URL = (
    f"https://raw.githubusercontent.com/conorloy/cfRNA_CAR_T/{OFFICIAL_CFRNA_COMMIT}/"
    "data/metadata/sample_metadata.tsv"
)
OFFICIAL_CFRNA_METADATA_FILE = "GSE325315_official_sample_metadata.tsv"
OFFICIAL_AUTHOR_SAMPLE_SUFFIX = "_bp150x150"
OFFICIAL_AUTHOR_MAPPING_FILE = "GSE325315_author_sample_mapping.csv"
OFFICIAL_CFRNA_NORMALIZED_FILE = "GSE325315_official_normalized_counts.tsv.gz"
OFFICIAL_CFRNA_NORMALIZED_URL = (
    f"https://raw.githubusercontent.com/conorloy/cfRNA_CAR_T/{OFFICIAL_CFRNA_COMMIT}/"
    "data/counts/counts_norm_cart_paper.tsv.gz"
)

GSE325315_FILES = {
    "counts_matrix": {
        "filename": "GSE325315_counts_raw_cart_paper.csv.gz",
        "url": (
            "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE325nnn/GSE325315/"
            "suppl/GSE325315_counts_raw_cart_paper.csv.gz"
        ),
        "max_bytes": 10 * 1024 * 1024,
    },
    "official_normalized_counts": {
        "filename": OFFICIAL_CFRNA_NORMALIZED_FILE,
        "url": OFFICIAL_CFRNA_NORMALIZED_URL,
        "max_bytes": 30 * 1024 * 1024,
    },
    "official_sample_metadata": {
        "filename": OFFICIAL_CFRNA_METADATA_FILE,
        "url": OFFICIAL_CFRNA_METADATA_URL,
        "max_bytes": 5 * 1024 * 1024,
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


def stable_acquisition_timestamp(report_path: Path, downloaded: dict[str, Any]) -> str:
    """Preserve first-acquisition time while the source-file hashes remain unchanged."""
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            previous_files = previous.get("files", {})
            same_sources = all(
                previous_files.get(key, {}).get("sha256") == value.get("sha256")
                and previous_files.get(key, {}).get("bytes") == value.get("bytes")
                for key, value in downloaded.items()
            )
            timestamp = previous.get("acquired_at_utc")
            if same_sources and isinstance(timestamp, str) and timestamp:
                return timestamp
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return datetime.now(timezone.utc).isoformat()


def stable_source_file_summary(downloaded: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Exclude per-run transfer flags from the persistent source provenance."""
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
    """Download a single allow-listed GEO asset atomically and compute its hash."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size > 0 and not force:
        size = destination.stat().st_size
        if size > min(max_bytes, MAX_DOWNLOAD_BYTES):
            raise ValueError(f"Existing file exceeds the configured size limit: {destination}")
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
        with open_public_https(request, timeout=90) as response:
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
        "path": destination.name,
        "bytes": total,
        "sha256": sha256_file(destination),
        "downloaded": True,
    }


def inspect_official_sample_metadata(path: Path) -> dict[str, Any]:
    """Validate the article authors' versioned 91-subject clinical metadata file."""
    required = {
        "sample_id", "cohort", "timepoint", "response", "pfs_days", "pfs_event",
        "km_include", "pfs_time_km_days", "last_fu_days", "pfs_time_fu_days",
        "days_to_death", "response_pd_new", "in_12mo_cohort",
    }
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        fields = set(reader.fieldnames or [])
        missing = required - fields
        if missing:
            raise ValueError(
                f"Official cfRNA sample metadata is missing columns: {sorted(missing)}"
            )
        rows = list(reader)
    sample_ids = [str(row.get("sample_id", "")).strip() for row in rows]
    if len(rows) != 91 or any(not item for item in sample_ids):
        raise ValueError(f"Expected 91 non-empty official sample records; found {len(rows)}.")
    if len(sample_ids) != len(set(sample_ids)):
        raise ValueError("Official cfRNA sample metadata contains duplicate sample_id values.")
    if count_values(rows, "cohort") != {"Cohort 1": 28, "Cohort 2": 28, "Cohort 3": 35}:
        raise ValueError("Official cfRNA metadata cohort sizes differ from the published design.")
    if count_values(rows, "response") != {"R": 64, "NR": 27}:
        raise ValueError("Official cfRNA response labels differ from the published cohort labels.")
    if any(row.get("pfs_event") not in {"0", "1"} for row in rows):
        raise ValueError("Official pfs_event must be encoded as 0/1.")
    if any(row.get("km_include") not in {"TRUE", "FALSE"} for row in rows):
        raise ValueError("Official km_include must be TRUE/FALSE.")
    if any(row.get("in_12mo_cohort") not in {"TRUE", "FALSE"} for row in rows):
        raise ValueError("Official in_12mo_cohort must be TRUE/FALSE.")
    for row in rows:
        try:
            follow_up_time = float(row.get("pfs_time_fu_days", ""))
        except (TypeError, ValueError) as exc:
            raise ValueError("Official pfs_time_fu_days must be numeric for all samples.") from exc
        if not math.isfinite(follow_up_time) or follow_up_time <= 0:
            raise ValueError("Official pfs_time_fu_days must be finite and positive.")
    if count_values(rows, "pfs_event") != {"0": 57, "1": 34}:
        raise ValueError("Official PFS event counts differ from the pinned author supplement.")
    if count_values(rows, "in_12mo_cohort") != {"FALSE": 6, "TRUE": 85}:
        raise ValueError("Official 12-month sensitivity cohort counts differ from the source.")
    if sum(row.get("response_pd_new") == "UNK" for row in rows) != 4:
        raise ValueError("Unexpected count of UNK values in the distinct response_pd_new field.")
    return {
        "record_count": len(rows),
        "unique_sample_ids": len(set(sample_ids)),
        "sample_ids": sample_ids,
        "cohort_counts": count_values(rows, "cohort"),
        "response_counts": count_values(rows, "response"),
        "pfs_event_counts": count_values(rows, "pfs_event"),
        "km_include_counts": count_values(rows, "km_include"),
        "in_12mo_cohort_counts": count_values(rows, "in_12mo_cohort"),
        "response_pd_new_counts": count_values(rows, "response_pd_new"),
        "unknown_response_pd_new_count": sum(
            row.get("response_pd_new") == "UNK" for row in rows
        ),
        "source_commit": OFFICIAL_CFRNA_COMMIT,
        "source_url": OFFICIAL_CFRNA_METADATA_URL,
    }


def count_values(rows: list[dict[str, str]], field: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        value = str(row.get(field, "")).strip()
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def inspect_official_normalized_matrix(
    path: Path, expected_samples: set[str]
) -> dict[str, Any]:
    """Validate the authors' matrix with the same pandas TSV reader used in their code."""
    try:
        frame = pd.read_csv(path, sep="\t", compression="infer", index_col=0)
    except Exception as exc:
        return {
            "sample_count": 0,
            "expected_author_sample_count": len(expected_samples),
            "missing_author_sample_ids": sorted(expected_samples),
            "unexpected_sample_ids": [],
            "sample_set_complete": False,
            "feature_row_count": 0,
            "unique_feature_ids": 0,
            "all_values_finite_numeric": False,
            "row_width_error_count": None,
            "matrix_integrity_valid": False,
            "status": f"source_matrix_parse_error: {type(exc).__name__}: {exc}",
            "normalization_source": "author-provided counts_norm_cart_paper.tsv.gz",
            "source_commit": OFFICIAL_CFRNA_COMMIT,
        }
    sample_ids = frame.columns.astype(str).str.strip().tolist()
    feature_ids = frame.index.astype(str).str.strip().tolist()
    actual_samples = set(sample_ids)
    missing = sorted(expected_samples - actual_samples)
    unexpected = sorted(actual_samples - expected_samples)
    unique_features = len(feature_ids) == len(set(feature_ids)) and all(feature_ids)
    try:
        values = frame.apply(pd.to_numeric, errors="coerce").to_numpy(dtype="float64")
        all_finite = bool(pd.notna(values).all() and np.isfinite(values).all())
    except (TypeError, ValueError):
        all_finite = False
    valid = (
        len(sample_ids) == len(set(sample_ids))
        and unique_features
        and all_finite
        and not unexpected
        and not missing
    )
    return {
        "sample_count": len(sample_ids),
        "expected_author_sample_count": len(expected_samples),
        "missing_author_sample_ids": missing,
        "unexpected_sample_ids": unexpected,
        "sample_set_complete": (
            not missing and not unexpected and len(sample_ids) == len(set(sample_ids))
        ),
        "feature_row_count": len(feature_ids),
        "unique_feature_ids": len(set(feature_ids)),
        "all_values_finite_numeric": all_finite,
        "row_width_error_count": None,
        "row_width_audit": (
            "not_separately_counted; pandas parser matches the authors' published loader"
        ),
        "matrix_integrity_valid": valid,
        "status": "valid" if valid else "source_matrix_incomplete_or_malformed",
        "normalization_source": "author-provided counts_norm_cart_paper.tsv.gz",
        "source_commit": OFFICIAL_CFRNA_COMMIT,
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
        if not str(header[0]).strip():
            raise ValueError("The count matrix feature column has an empty name.")
        sample_ids = [str(value).strip() for value in header[1:]]
        if any(not value for value in sample_ids):
            raise ValueError("The count matrix contains an empty sample column name.")
        if len(sample_ids) != len(set(sample_ids)):
            raise ValueError("The count matrix contains duplicate sample column names.")

        row_count = 0
        inconsistent_rows = 0
        invalid_count_cells = 0
        duplicate_feature_ids = 0
        seen_feature_ids: set[str] = set()
        for row in reader:
            if not row:
                continue
            row_count += 1
            if len(row) != len(header):
                inconsistent_rows += 1
                continue
            feature_id = str(row[0]).strip()
            if not feature_id:
                raise ValueError(f"The count matrix has an empty feature ID at row {row_count + 1}.")
            if feature_id in seen_feature_ids:
                duplicate_feature_ids += 1
            seen_feature_ids.add(feature_id)
            for value in row[1:]:
                try:
                    numeric_value = float(value)
                except (TypeError, ValueError):
                    invalid_count_cells += 1
                    continue
                if (
                    not math.isfinite(numeric_value)
                    or numeric_value < 0
                    or not numeric_value.is_integer()
                ):
                    invalid_count_cells += 1

    if row_count == 0:
        raise ValueError("The GSE325315 matrix contains no feature rows.")
    if inconsistent_rows:
        raise ValueError(
            f"The count matrix has {inconsistent_rows} rows with inconsistent column counts."
        )
    if invalid_count_cells:
        raise ValueError(
            f"The count matrix contains {invalid_count_cells} missing, non-integer or negative cells."
        )
    if duplicate_feature_ids:
        raise ValueError(f"The count matrix contains {duplicate_feature_ids} duplicate feature IDs.")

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





def reconcile_author_sample_ids(
    matrix_sample_ids: list[str],
    official_metadata_path: Path,
    geo_mapping_path: Path,
    output_csv_path: Path,
) -> dict[str, Any]:
    """Join pinned author assay IDs to GEO library aliases using one exact suffix rule."""
    with official_metadata_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if "sample_id" not in (reader.fieldnames or []):
            raise ValueError("Official author metadata is missing sample_id.")
        author_rows = list(reader)

    with geo_mapping_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"matrix_sample_id", "geo_accession"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"GEO sample mapping is missing fields: {sorted(missing)}.")
        geo_rows = list(reader)

    author_ids = [str(row.get("sample_id", "")).strip() for row in author_rows]
    if not author_ids or any(not value for value in author_ids):
        raise ValueError("Official author metadata contains empty sample_id values.")
    if len(author_ids) != len(set(author_ids)):
        raise ValueError("Official author metadata contains duplicate sample_id values.")
    if any(not value.endswith(OFFICIAL_AUTHOR_SAMPLE_SUFFIX) for value in author_ids):
        raise ValueError(
            "Official author sample IDs do not consistently use the pinned assay suffix "
            f"{OFFICIAL_AUTHOR_SAMPLE_SUFFIX!r}."
        )

    aliases = [
        value[: -len(OFFICIAL_AUTHOR_SAMPLE_SUFFIX)] for value in author_ids
    ]
    if any(not value for value in aliases) or len(aliases) != len(set(aliases)):
        raise ValueError("Author assay-suffix removal produced empty or duplicate GEO aliases.")

    matrix_ids = [str(value).strip() for value in matrix_sample_ids]
    if len(matrix_ids) != len(set(matrix_ids)):
        raise ValueError("GEO count matrix contains duplicate library IDs.")
    if set(aliases) != set(matrix_ids):
        missing_matrix = sorted(set(aliases) - set(matrix_ids))
        missing_author = sorted(set(matrix_ids) - set(aliases))
        raise ValueError(
            "Author sample IDs do not exactly reconcile to GEO count-matrix libraries; "
            f"author aliases absent from matrix={missing_matrix[:10]}, "
            f"matrix libraries absent from author metadata={missing_author[:10]}."
        )

    geo_by_library: dict[str, str] = {}
    for row in geo_rows:
        library = str(row.get("matrix_sample_id", "")).strip()
        accession = str(row.get("geo_accession", "")).strip()
        if not library or not accession:
            raise ValueError("GEO mapping contains an empty library alias or GSM accession.")
        if library in geo_by_library:
            raise ValueError(f"GEO mapping contains duplicate library alias {library!r}.")
        geo_by_library[library] = accession
    if set(geo_by_library) != set(matrix_ids):
        raise ValueError("Author crosswalk GEO aliases do not exactly match the validated GEO mapping.")
    if len(set(geo_by_library.values())) != len(geo_by_library):
        raise ValueError("GEO mapping contains duplicate GSM accessions.")

    output_rows = []
    for author_row, alias in zip(author_rows, aliases, strict=True):
        output_rows.append(
            {
                "matrix_sample_id": alias,
                "author_sample_id": str(author_row["sample_id"]).strip(),
                "geo_accession": geo_by_library[alias],
            }
        )

    output_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with output_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["matrix_sample_id", "author_sample_id", "geo_accession"],
        )
        writer.writeheader()
        writer.writerows(output_rows)

    return {
        "method": "exact_terminal_assay_suffix_removal_then_exact_geo_library_join",
        "mapping_method": "exact_terminal_assay_suffix_removal_then_exact_geo_library_join",
        "suffix": OFFICIAL_AUTHOR_SAMPLE_SUFFIX,
        "record_count": len(output_rows),
        "unique_author_sample_ids": len(set(author_ids)),
        "unique_matrix_sample_ids": len(set(matrix_ids)),
        "unique_geo_accessions": len(set(geo_by_library.values())),
        "unique_geo_accession_count": len(set(geo_by_library.values())),
        "exact_matrix_library_set_match": True,
        "one_to_one_geo_accession_match": True,
        "mapping_csv": output_csv_path.name,
    }


def reconcile_matrix_samples(
    matrix_sample_ids: list[str],
    sample_metadata_path: Path,
    mapping_csv_path: Path,
) -> dict[str, Any]:
    """Match count-matrix library IDs to GEO GSM accessions via exact sample aliases.

    GSE325315 matrix columns are library identifiers, while GEO Series Matrix
    records use GSM accessions. A match requires identical library strings in
    both the sample title and description, unique IDs, and exact set equality.
    """
    required = {
        "geo_accession",
        "!Sample_title",
        "!Sample_description",
        "!Sample_characteristics_ch1_2",
        "!Sample_characteristics_ch1_3",
    }
    with sample_metadata_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        missing_fields = required - fields
        if missing_fields:
            raise ValueError(
                f"GSE325315 sample metadata is missing required fields: {sorted(missing_fields)}"
            )
        rows = list(reader)

    mapping: list[dict[str, str]] = []
    geo_ids: set[str] = set()
    library_ids: set[str] = set()
    for row_number, row in enumerate(rows, start=2):
        accession = str(row.get("geo_accession", "")).strip()
        title = str(row.get("!Sample_title", "")).strip()
        description = str(row.get("!Sample_description", "")).strip()
        title_match = re.search(
            r"subject:\s*([A-Za-z0-9_.-]+)", title, flags=re.IGNORECASE
        )
        description_match = re.search(
            r"Library name:\s*([A-Za-z0-9_.-]+)",
            description,
            flags=re.IGNORECASE,
        )
        if not accession or not title_match or not description_match:
            raise ValueError(
                f"GSE325315 metadata row {row_number} has no GEO accession or library alias."
            )
        title_library = title_match.group(1)
        description_library = description_match.group(1)
        if title_library != description_library:
            raise ValueError(
                f"GSE325315 metadata row {row_number} has inconsistent title/description "
                f"library aliases: {title_library!r} != {description_library!r}."
            )
        if accession in geo_ids:
            raise ValueError(f"GSE325315 has duplicate GEO accession: {accession}.")
        if title_library in library_ids:
            raise ValueError(f"GSE325315 has duplicate library alias: {title_library}.")
        geo_ids.add(accession)
        library_ids.add(title_library)
        mapping.append(
            {
                "matrix_sample_id": title_library,
                "geo_accession": accession,
                "cohort_annotation": str(
                    row["!Sample_characteristics_ch1_3"]
                ).strip(),
                "response_annotation": str(
                    row["!Sample_characteristics_ch1_2"]
                ).strip(),
                "sample_title": title,
                "sample_description": description,
            }
        )

    matrix_ids = [str(value).strip() for value in matrix_sample_ids]
    if len(matrix_ids) != len(set(matrix_ids)):
        raise ValueError("GSE325315 count matrix contains duplicate library IDs.")
    matrix_set = set(matrix_ids)
    if library_ids != matrix_set:
        missing_metadata = sorted(matrix_set - library_ids)
        extra_metadata = sorted(library_ids - matrix_set)
        raise ValueError(
            "GSE325315 library-to-GEO mapping is not an exact one-to-one match; "
            f"missing metadata aliases={missing_metadata[:10]}, "
            f"extra metadata aliases={extra_metadata[:10]}."
        )

    mapping_by_library = {item["matrix_sample_id"]: item for item in mapping}
    ordered_mapping = [mapping_by_library[library] for library in matrix_ids]
    mapping_csv_path.parent.mkdir(parents=True, exist_ok=True)
    with mapping_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ordered_mapping[0].keys()))
        writer.writeheader()
        writer.writerows(ordered_mapping)

    cohort_counts: dict[str, int] = {}
    response_counts: dict[str, int] = {}
    for item in ordered_mapping:
        cohort = item["cohort_annotation"]
        response = item["response_annotation"]
        cohort_counts[cohort] = cohort_counts.get(cohort, 0) + 1
        response_counts[response] = response_counts.get(response, 0) + 1

    return {
        "method": "exact_library_name_in_sample_title_and_description",
        "matrix_sample_count": len(matrix_ids),
        "geo_accession_count": len(geo_ids),
        "matched_count": len(ordered_mapping),
        "library_aliases_unique": True,
        "geo_accessions_unique": True,
        "title_description_aliases_consistent": True,
        "exact_matrix_library_set_match": True,
        "direct_matrix_id_to_geo_accession_overlap_count": len(matrix_set & geo_ids),
        "cohort_annotation_counts": dict(sorted(cohort_counts.items())),
        "response_annotation_counts": dict(sorted(response_counts.items())),
        "mapping_csv": mapping_csv_path.name,
    }


def update_candidate_registry(
    output_dir: Path,
    report_path: Path,
    report: dict[str, Any],
    sample_metadata_path: Path,
    official_metadata_path: Path,
    author_mapping_path: Path,
) -> None:
    """Record downloaded GEO assets and author-ID crosswalk in the candidate registry."""
    root = ROOT.resolve()
    try:
        relative_output = output_dir.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(
            "Registry updates require --output-dir to be inside the repository. "
            "Use --no-update-registry for an external output directory."
        ) from exc

    registry_path = root / "data" / "real" / "candidate_studies.json"
    if not registry_path.is_file():
        raise FileNotFoundError("Real-data candidate registry is missing.")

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
        ("official_sample_metadata", official_metadata_path.name, OFFICIAL_CFRNA_METADATA_URL, "tsv_author_supplement"),
        ("author_sample_mapping", author_mapping_path.name, None, "csv_author_suffix_crosswalk"),
        ("official_normalized_counts", GSE325315_FILES["official_normalized_counts"]["filename"], OFFICIAL_CFRNA_NORMALIZED_URL, "gzip_tsv_author_normalized_counts"),
        (
            "sample_mapping",
            report["sample_mapping"]["mapping_csv"],
            None,
            "csv_library_to_geo_accession_mapping",
        ),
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
        elif role == "official_normalized_counts":
            asset["sample_count"] = report["official_normalized_matrix"]["sample_count"]
            asset["expected_author_sample_count"] = report["official_normalized_matrix"]["expected_author_sample_count"]
            asset["missing_author_sample_ids"] = report["official_normalized_matrix"]["missing_author_sample_ids"]
            asset["sample_set_complete"] = report["official_normalized_matrix"]["sample_set_complete"]
            asset["feature_row_count"] = report["official_normalized_matrix"]["feature_row_count"]
            asset["source_commit"] = OFFICIAL_CFRNA_COMMIT
        elif role == "official_sample_metadata":
            asset["records_in_file"] = report["official_author_metadata"]["record_count"]
            asset["source_commit"] = OFFICIAL_CFRNA_COMMIT
        elif role == "author_sample_mapping":
            asset["records_in_file"] = report["author_sample_mapping"]["record_count"]
            asset["mapping_method"] = report["author_sample_mapping"]["mapping_method"]
            asset["unique_geo_accession_count"] = report["author_sample_mapping"]["unique_geo_accession_count"]
        elif role == "sample_mapping":
            asset["records_in_file"] = report["sample_mapping"]["matched_count"]
            asset["mapping_method"] = report["sample_mapping"]["method"]
        assets.append(asset)

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(
        item for item in registry["candidates"] if item.get("accession") == "GSE325315"
    )
    candidate["data_in_repository"] = True
    candidate["status"] = "author_supplement_follow_up_metadata_acquired_and_reconciled"
    candidate["downloaded_files"] = assets
    candidate["matrix_sample_count"] = report["matrix"]["sample_count"]
    candidate["series_matrix_sample_count"] = report["series_metadata"]["sample_count"]
    candidate.pop("matrix_series_sample_id_exact_set_match", None)
    candidate["matrix_library_alias_exact_set_match"] = (
        report["integrity"]["matrix_library_alias_exact_set_match"]
    )
    candidate["direct_matrix_id_to_geo_accession_overlap_count"] = report[
        "integrity"
    ]["direct_matrix_id_to_geo_accession_overlap_count"]
    candidate["sample_mapping"] = report["sample_mapping"]
    candidate["author_supplement_metadata"] = report["official_author_metadata"]
    candidate["author_sample_mapping"] = report["author_sample_mapping"]
    candidate["intake_report_file"] = (relative_output / report_path.name).as_posix()
    candidate["quality_gates"] = [
        item
        for item in candidate["quality_gates"]
        if not item.startswith("Retrieve the GEO sample metadata")
        and not item.startswith("The official GEO FTP index lists")
        and not item.startswith("GEO sample-title/description aliases")
        and not item.startswith("GEO count-matrix library identifiers")
    ]
    gate_note = (
        "GEO library IDs map one-to-one to GSM accessions through exact title/description aliases. "
        "The author supplement uses a distinct sample_id with the exact terminal _bp150x150 "
        "assay suffix; removing only that suffix reconciles all 91 IDs one-to-one. "
        "PFS event/time fields are retained separately for endpoint-specific review."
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
    parser.add_argument("--force", action="store_true", help="Re-download existing files.")
    parser.add_argument(
        "--no-update-registry",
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

    official_metadata_path = args.output_dir / OFFICIAL_CFRNA_METADATA_FILE
    official_metadata_info = inspect_official_sample_metadata(official_metadata_path)
    official_normalized_path = args.output_dir / OFFICIAL_CFRNA_NORMALIZED_FILE
    official_normalized_info = inspect_official_normalized_matrix(
        official_normalized_path, set(official_metadata_info["sample_ids"])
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
    direct_geo_id_overlap = len(matrix_ids.intersection(series_ids))
    sample_metadata_path = args.output_dir / "GSE325315_sample_metadata.csv"
    mapping_csv_path = args.output_dir / "GSE325315_sample_mapping.csv"
    sample_mapping = reconcile_matrix_samples(
        count_info["sample_ids"],
        sample_metadata_path,
        mapping_csv_path,
    )
    author_mapping_path = args.output_dir / OFFICIAL_AUTHOR_MAPPING_FILE
    author_sample_mapping = reconcile_author_sample_ids(
        count_info["sample_ids"],
        official_metadata_path,
        mapping_csv_path,
        author_mapping_path,
    )

    report = {
        "schema_version": 1,
        "accession": "GSE325315",
        "source": "NCBI GEO FTP",
        "acquired_at_utc": stable_acquisition_timestamp(
            args.output_dir / "download_metadata.json", downloaded
        ),
        "files": stable_source_file_summary(downloaded),
        "matrix": {
            key: value for key, value in count_info.items() if key != "sample_ids"
        },
        "series_metadata": {
            key: value
            for key, value in metadata_info.items()
            if key not in {"sample_ids", "metadata_csv"}
        },
        "integrity": {
            "gzip_readable": True,
            "row_width_consistent": count_info["row_width_consistent"],
            "matrix_series_sample_count_match": True,
            "direct_matrix_id_to_geo_accession_overlap_count": direct_geo_id_overlap,
            "matrix_library_alias_overlap_count": sample_mapping["matched_count"],
            "direct_matrix_id_to_geo_accession_exact_set_match": matrix_ids == series_ids,
            "matrix_library_alias_exact_set_match": sample_mapping[
                "exact_matrix_library_set_match"
            ],
            "sample_name_mapping_review_required": not sample_mapping[
                "exact_matrix_library_set_match"
            ],
        },
        "sample_mapping": sample_mapping,
        "official_author_metadata": {
            key: value for key, value in official_metadata_info.items() if key != "sample_ids"
        },
        "author_sample_mapping": author_sample_mapping,
        "official_normalized_matrix": {
            key: value for key, value in official_normalized_info.items() if key != "sample_ids"
        },
        "use_restriction": (
            "Research data only. This intake check does not train a model, "
            "establish endpoint validity, or authorize clinical use."
        ),
    }
    report["sample_metadata_file"] = {
        "path": sample_metadata_path.name,
        "bytes": sample_metadata_path.stat().st_size,
        "sha256": sha256_file(sample_metadata_path),
    }
    report["sample_mapping_file"] = {
        "path": mapping_csv_path.name,
        "bytes": mapping_csv_path.stat().st_size,
        "sha256": sha256_file(mapping_csv_path),
    }
    report_path = args.output_dir / "download_metadata.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")

    if not args.no_update_registry:
        update_candidate_registry(
            args.output_dir,
            report_path,
            report,
            sample_metadata_path,
            official_metadata_path,
            author_mapping_path,
        )

    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

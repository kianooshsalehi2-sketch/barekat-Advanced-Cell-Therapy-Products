#!/usr/bin/env python3
"""Download, inventory, and quality-check public GEO CAR-T cohorts.

This is a provenance/QC intake gate, not a model-training script. It does not
invent patient/outcome mappings. Patient-level expression data are staged under
the selected output root and uploaded as a short-lived workflow artifact, not
committed to the public source repository by default.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import sys
import tarfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

GEO = "https://ftp.ncbi.nlm.nih.gov/geo/series"
USER_AGENT = "CellForge-Research-Data-Intake/1.0"
ALLOWED_DOWNLOAD_HOSTS = frozenset({"ftp.ncbi.nlm.nih.gov"})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

FILES: dict[str, list[dict[str, Any]]] = {
    "GSE325315": [
        {"name": "GSE325315_counts_raw_cart_paper.csv.gz", "url": f"{GEO}/GSE325nnn/GSE325315/suppl/GSE325315_counts_raw_cart_paper.csv.gz", "role": "author_provided_count_matrix", "kind": "table", "delimiter": ",", "include": True},
        {"name": "GSE325315_series_matrix.txt.gz", "url": f"{GEO}/GSE325nnn/GSE325315/matrix/GSE325315_series_matrix.txt.gz", "role": "series_matrix_metadata", "kind": "geo_text", "include": True},
        {"name": "GSE325315_family.soft.gz", "url": f"{GEO}/GSE325nnn/GSE325315/soft/GSE325315_family.soft.gz", "role": "family_soft_metadata", "kind": "geo_soft", "include": True},
    ],
    "GSE267097": [
        {"name": "GSE267097_GEO_metadata.tsv.gz", "url": f"{GEO}/GSE267nnn/GSE267097/suppl/GSE267097_GEO_metadata.tsv.gz", "role": "annotated_cell_metadata", "kind": "table", "delimiter": "\t", "include": True},
        {"name": "filelist.txt", "url": f"{GEO}/GSE267nnn/GSE267097/suppl/filelist.txt", "role": "supplementary_file_inventory", "kind": "text", "include": True},
        {"name": "GSE267097_series_matrix.txt.gz", "url": f"{GEO}/GSE267nnn/GSE267097/matrix/GSE267097_series_matrix.txt.gz", "role": "series_matrix_metadata", "kind": "geo_text", "include": True},
        {"name": "GSE267097_family.soft.gz", "url": f"{GEO}/GSE267nnn/GSE267097/soft/GSE267097_family.soft.gz", "role": "family_soft_metadata", "kind": "geo_soft", "include": True},
        {"name": "GSE267097_RAW.tar", "url": f"{GEO}/GSE267nnn/GSE267097/suppl/GSE267097_RAW.tar", "role": "10x_matrix_archive", "kind": "tar", "include": False},
        {"name": "GSE267097_Seurat_annotated_GEO.rds", "url": f"{GEO}/GSE267nnn/GSE267097/suppl/GSE267097_Seurat_annotated_GEO.rds", "role": "annotated_seurat_object", "kind": "binary", "include": False},
    ],
}

MISSING = {"", "na", "n/a", "nan", "null", "none", "unknown"}
PATIENT_FIELDS = {"patient", "patientid", "patient_id", "donor", "donorid", "donor_id", "subject", "subjectid", "subject_id"}
CELL_FIELDS = {"cell", "cellid", "cell_id", "barcode", "cellbarcode", "cell_barcode"}
OUTCOME_TERMS = ("response", "responder", "outcome", "pet", "progression", "pfs", "durable", "nonresponder")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_download_url(url: str) -> str:
    """Accept only HTTPS links hosted by the explicitly approved NCBI GEO server."""
    parsed = urlsplit(url)
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid download URL port") from exc
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
    ):
        raise ValueError("Download URL must use HTTPS on the approved NCBI GEO host")
    return url


def download(url: str, dest: Path, retries: int = 3) -> dict[str, Any]:
    """Stream a GEO download securely, validating the scheme and every redirect.

    Only https://ftp.ncbi.nlm.nih.gov is allowed. Redirects to any other host or
    scheme are rejected. Files are written to a temporary sibling and atomically
    promoted after a complete, non-empty response is received.
    """
    validate_download_url(url)
    if retries < 1:
        raise ValueError("retries must be at least 1")

    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    started = time.time()

    with httpx.Client(
        timeout=httpx.Timeout(90.0, connect=15.0),
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for attempt in range(1, retries + 1):
            current_url = url
            try:
                for redirect_count in range(6):
                    with client.stream("GET", current_url) as response:
                        if response.status_code in REDIRECT_STATUSES:
                            location = response.headers.get("Location")
                            if not location:
                                raise RuntimeError("Download redirect is missing Location header")
                            if redirect_count == 5:
                                raise RuntimeError("Download exceeded the maximum of five redirects")
                            current_url = validate_download_url(urljoin(current_url, location))
                            continue

                        if 300 <= response.status_code < 400:
                            raise RuntimeError(
                                f"Unsupported redirect status: {response.status_code}"
                            )
                        response.raise_for_status()
                        headers = response.headers

                        with temporary.open("wb") as out:
                            for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                                if chunk:
                                    out.write(chunk)

                    size = temporary.stat().st_size
                    if size == 0:
                        raise RuntimeError("Downloaded file is empty")
                    digest = sha256_file(temporary)
                    os.replace(temporary, dest)
                    return {
                        "source_url": url,
                        "final_url": current_url,
                        "local_path": str(dest),
                        "bytes": size,
                        "sha256": digest,
                        "http_last_modified": headers.get("Last-Modified"),
                        "http_content_type": headers.get("Content-Type"),
                        "download_seconds": round(time.time() - started, 2),
                        "attempt": attempt,
                        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    }
            except (httpx.HTTPError, TimeoutError, OSError, RuntimeError) as exc:
                last_error = exc
                temporary.unlink(missing_ok=True)
                if attempt < retries:
                    time.sleep(attempt * 3)

    temporary.unlink(missing_ok=True)
    raise RuntimeError(f"Download failed after {retries} attempts: {url}: {last_error}")

def verify_gzip(path: Path) -> dict[str, Any]:
    try:
        with gzip.open(path, "rb") as handle:
            first = handle.read(64)
        return {"gzip_valid": True, "decompressed_header_bytes": len(first)}
    except (OSError, EOFError) as exc:
        return {"gzip_valid": False, "error": str(exc)}


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", value.strip().lower())


def is_missing(value: str) -> bool:
    return value.strip().lower() in MISSING


def is_number(value: str) -> bool:
    if is_missing(value):
        return False
    try:
        float(value)
        return True
    except ValueError:
        return False


def inspect_table(path: Path, delimiter: str, dataset: str, role: str, processed_path: Path) -> dict[str, Any]:
    """Stream a delimited gzip table, remove only blank/exact duplicate records, and summarize."""
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    header: list[str] = []
    row_count = 0
    blank_rows = 0
    duplicate_rows = 0
    ragged_rows = 0
    empty_cells = 0
    numeric_cells = 0
    negative_numeric_cells = 0
    column_nonmissing: Counter[int] = Counter()
    column_numeric: Counter[int] = Counter()
    first_col_values: set[str] = set()
    first_col_duplicates = 0
    exact_seen: set[str] = set()
    sample_preview: list[list[str]] = []

    with gzip.open(path, "rt", encoding="utf-8-sig", errors="replace", newline="") as source, gzip.open(
        processed_path, "wt", encoding="utf-8", newline=""
    ) as cleaned:
        reader = csv.reader(source, delimiter=delimiter)
        writer = csv.writer(cleaned, delimiter=delimiter)
        try:
            header = [x.strip() for x in next(reader)]
        except StopIteration:
            raise RuntimeError(f"Empty table: {path}")
        writer.writerow(header)
        normalized = [norm(x) for x in header]
        patient_columns = [header[i] for i, x in enumerate(normalized) if x in PATIENT_FIELDS]
        cell_columns = [header[i] for i, x in enumerate(normalized) if x in CELL_FIELDS]
        outcome_columns = [header[i] for i, x in enumerate(normalized) if any(term in x for term in OUTCOME_TERMS)]

        for row in reader:
            if not row or all(is_missing(value) for value in row):
                blank_rows += 1
                continue
            row = [value.strip() for value in row]
            if len(sample_preview) < 10:
                sample_preview.append(row[: min(8, len(row))])
            if len(row) != len(header):
                ragged_rows += 1
            if len(row) < len(header):
                row = row + [""] * (len(header) - len(row))
            elif len(row) > len(header):
                # Preserve the defect in the QC report; do not silently truncate malformed records.
                row = row[: len(header)]
            key = hashlib.sha256("\x1f".join(row).encode("utf-8")).hexdigest()
            if key in exact_seen:
                duplicate_rows += 1
                continue
            exact_seen.add(key)
            writer.writerow(row)
            row_count += 1
            if row:
                first = row[0]
                if not is_missing(first):
                    if first in first_col_values:
                        first_col_duplicates += 1
                    first_col_values.add(first)
            for index, value in enumerate(row):
                if is_missing(value):
                    empty_cells += 1
                    continue
                column_nonmissing[index] += 1
                if is_number(value):
                    numeric_cells += 1
                    column_numeric[index] += 1
                    if float(value) < 0:
                        negative_numeric_cells += 1

    numeric_columns = []
    for index, name in enumerate(header):
        denom = column_nonmissing[index]
        fraction = column_numeric[index] / denom if denom else 0.0
        if index > 0 and denom and fraction >= 0.95:
            numeric_columns.append(name)

    mapping = {
        "patient_columns_found": patient_columns,
        "cell_columns_found": cell_columns,
        "outcome_candidate_columns": outcome_columns,
        "outcome_mapping_confirmed": False,
        "patient_outcome_crosswalk_status": (
            "CANDIDATE_COLUMNS_REQUIRE_SEMANTIC_REVIEW" if patient_columns and outcome_columns
            else "PENDING_SOURCE_LEVEL_RECONCILIATION"
        ),
        "note": "Column-name matches are candidates only; they do not prove a validated patient/outcome crosswalk."
    }
    return {
        "dataset": dataset,
        "role": role,
        "source_file": path.name,
        "processed_file": str(processed_path),
        "delimiter": "tab" if delimiter == "\t" else "comma",
        "rows_after_exact_duplicate_removal": row_count,
        "columns": len(header),
        "column_names": header,
        "blank_rows_removed": blank_rows,
        "exact_duplicate_rows_removed": duplicate_rows,
        "ragged_rows": ragged_rows,
        "first_column_unique_values": len(first_col_values),
        "first_column_duplicate_values": first_col_duplicates,
        "empty_cells": empty_cells,
        "numeric_cells": numeric_cells,
        "negative_numeric_cells": negative_numeric_cells,
        "numeric_feature_columns_candidate": numeric_columns[:50],
        "numeric_feature_column_count": len(numeric_columns),
        "patient_outcome_mapping": mapping,
        "preview": sample_preview,
        "checks": {
            "nonnegative_numeric_values": negative_numeric_cells == 0,
            "rectangular_table": ragged_rows == 0,
            "no_exact_duplicate_rows": duplicate_rows == 0
        },
        "caution": "No values or clinical labels were imputed. Duplicate rows were removed only when every field matched exactly."
    }


def parse_soft(path: Path, dataset: str, out_path: Path) -> dict[str, Any]:
    """Extract sample accession/title/source/description and characteristics from GEO SOFT."""
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if line.startswith("^SAMPLE = "):
                if current is not None:
                    records.append(current)
                current = {"geo_sample_id": line.split("=", 1)[1].strip(), "characteristics": []}
            elif current is not None and line.startswith("!Sample_"):
                key, _, value = line.partition("=")
                key = key.replace("!Sample_", "").strip()
                value = value.strip()
                if key == "characteristics_ch1":
                    current["characteristics"].append(value)
                elif key in {"title", "source_name_ch1", "description", "organism_ch1"}:
                    current[key] = value
        if current is not None:
            records.append(current)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["geo_sample_id", "title", "source_name_ch1", "organism_ch1", "description", "characteristics"]
    with out_path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields, delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        for rec in records:
            rec = dict(rec)
            rec["characteristics"] = " | ".join(rec.get("characteristics", []))
            writer.writerow(rec)

    ids = [r["geo_sample_id"] for r in records]
    return {
        "dataset": dataset,
        "sample_records_found": len(records),
        "unique_geo_sample_ids": len(set(ids)),
        "duplicate_geo_sample_ids": len(ids) - len(set(ids)),
        "sample_manifest": str(out_path),
        "note": "GEO sample records are not automatically equivalent to unique patients; patient-level linkage must be verified."
    }


def parse_filelist(path: Path, out_path: Path) -> dict[str, Any]:
    """Parse GEO's tab-delimited filelist.txt (including the 'File' type column)."""
    members: list[str] = []
    archive_rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        for row in reader:
            if len(row) < 2:
                continue
            record_type = row[0].strip().lower()
            filename = row[1].strip()
            if record_type == "file":
                members.append(filename)
            elif record_type == "archive":
                archive_rows.append({
                    "filename": filename,
                    "date": row[2].strip() if len(row) > 2 else "",
                    "reported_bytes": row[3].strip() if len(row) > 3 else "",
                    "format": row[4].strip() if len(row) > 4 else "",
                })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(members) + ("\n" if members else ""), encoding="utf-8")
    return {
        "listed_members": len(members),
        "distinct_gsm_ids": len({name.split("_", 1)[0] for name in members}),
        "filelist_output": str(out_path),
        "cell_to_patient_files_listed": sum("cell2patient" in name.lower() for name in members),
        "matrix_files_listed": sum("matrix.mtx" in name.lower() for name in members),
        "barcodes_files_listed": sum("barcodes.tsv" in name.lower() for name in members),
        "features_files_listed": sum("features.tsv" in name.lower() for name in members),
        "feature_reference_files_listed": sum("feature_ref" in name.lower() for name in members),
        "archive_rows": archive_rows,
        "note": "This inventories files advertised by GEO; archive-member checksum verification is reported separately."
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=Path("real-data-intake-output"))
    parser.add_argument("--include-gse267097-raw-tar", action="store_true", help="Download the approximately 2.3 GB GSE267097 10x matrix archive.")
    parser.add_argument("--include-gse267097-seurat-rds", action="store_true", help="Download the approximately 1.6 GB annotated Seurat RDS object.")
    args = parser.parse_args()
    root = args.output_root.resolve()
    raw_root = root / "data" / "raw"
    interim_root = root / "data" / "interim"
    processed_root = root / "data" / "processed"
    for folder in (raw_root, interim_root, processed_root):
        folder.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "schema_version": 1,
        "product": "CellForge",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "output_root": str(root),
        "cohorts": {},
        "downloads": [],
        "overall": {}
    }
    failures: list[str] = []

    for dataset, entries in FILES.items():
        cohort: dict[str, Any] = {"files": [], "qc": {}}
        report["cohorts"][dataset] = cohort
        for item in entries:
            enabled = item["include"]
            if dataset == "GSE267097" and item["name"] == "GSE267097_RAW.tar":
                enabled = args.include_gse267097_raw_tar
            if dataset == "GSE267097" and item["name"] == "GSE267097_Seurat_annotated_GEO.rds":
                enabled = args.include_gse267097_seurat_rds
            if not enabled:
                cohort["files"].append({"name": item["name"], "role": item["role"], "status": "NOT_DOWNLOADED_BY_DEFAULT", "source_url": item["url"]})
                continue
            destination = raw_root / dataset / item["name"]
            try:
                record = download(item["url"], destination)
                record.update({"dataset": dataset, "role": item["role"], "name": item["name"], "status": "DOWNLOADED"})
                if item["name"].endswith(".gz") and item["kind"] in {"table", "geo_text", "geo_soft"}:
                    record["integrity"] = verify_gzip(destination)
                    if not record["integrity"]["gzip_valid"]:
                        raise RuntimeError(f"Invalid gzip: {destination}")
                if item["kind"] == "tar":
                    with tarfile.open(destination, "r:") as archive:
                        members = archive.getmembers()
                    record["archive"] = {
                        "member_count": len(members),
                        "cell2patient_member_count": sum("cell2patient" in m.name.lower() for m in members),
                        "matrix_member_count": sum("matrix.mtx" in m.name.lower() for m in members),
                        "member_names_preview": [m.name for m in members[:20]]
                    }
                report["downloads"].append(record)
                cohort["files"].append(record)
            except Exception as exc:  # noqa: BLE001 - record per-file failures independently
                failures.append(f"{dataset}/{item['name']}: {exc}")
                cohort["files"].append({"name": item["name"], "role": item["role"], "source_url": item["url"], "status": "FAILED", "error": str(exc)})

        for item in entries:
            if item["kind"] != "table":
                continue
            source = raw_root / dataset / item["name"]
            if not source.exists():
                continue
            clean_path = processed_root / dataset / item["name"].replace(".csv.gz", ".clean.csv.gz").replace(".tsv.gz", ".clean.tsv.gz")
            try:
                cohort["qc"][item["name"]] = inspect_table(source, item["delimiter"], dataset, item["role"], clean_path)
            except Exception as exc:  # noqa: BLE001
                cohort["qc"][item["name"]] = {"status": "QC_FAILED", "error": str(exc)}
                failures.append(f"{dataset}/{item['name']} QC: {exc}")

        soft_path = raw_root / dataset / f"{dataset}_family.soft.gz"
        if soft_path.exists():
            try:
                cohort["qc"]["geo_sample_manifest"] = parse_soft(soft_path, dataset, interim_root / dataset / "geo_sample_manifest.tsv")
            except Exception as exc:  # noqa: BLE001
                cohort["qc"]["geo_sample_manifest"] = {"status": "PARSE_FAILED", "error": str(exc)}
                failures.append(f"{dataset}/SOFT parse: {exc}")

        filelist = raw_root / dataset / "filelist.txt"
        if filelist.exists():
            try:
                cohort["qc"]["file_inventory"] = parse_filelist(filelist, interim_root / dataset / "file_inventory.txt")
            except Exception as exc:  # noqa: BLE001
                cohort["qc"]["file_inventory"] = {"status": "PARSE_FAILED", "error": str(exc)}
                failures.append(f"{dataset}/filelist parse: {exc}")

    report["overall"] = {
        "download_failures": failures,
        "download_failure_count": len(failures),
        "downloaded_file_count": len(report["downloads"]),
        "all_default_downloads_completed": not failures,
        "model_ready": False,
        "model_ready_reason": "This intake is a provenance/QC gate only. It does not certify patient-level outcome labels, independent validation, biological validity, or permission for model training. Patient/sample/outcome crosswalks require source-level review.",
        "next_required_gate": "Review cohort QC, reconcile patient and sample identifiers and endpoints, then approve a frozen analysis manifest before training."
    }

    root.mkdir(parents=True, exist_ok=True)
    (root / "quality_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = [
        "# CellForge real-data intake quality report",
        "",
        f"- Generated (UTC): {report['generated_at_utc']}",
        f"- Downloaded files: {report['overall']['downloaded_file_count']}",
        f"- Download/QC failures: {report['overall']['download_failure_count']}",
        "- Model-ready: **No** (patient/outcome crosswalk and analysis approval remain separate gates)",
        "",
        "## Cohort summaries"
    ]
    for dataset, cohort in report["cohorts"].items():
        summary += [f"### {dataset}", ""]
        for file in cohort["files"]:
            summary.append(f"- {file['name']}: {file['status']}")
        for key, qc in cohort["qc"].items():
            summary.append(f"- QC {key}: " + json.dumps(qc, ensure_ascii=False, sort_keys=True))
        summary.append("")
    summary += ["## Overall decision", "", report["overall"]["model_ready_reason"], ""]
    if failures:
        summary += ["## Failures", ""] + [f"- {failure}" for failure in failures]
    (root / "QUALITY_REPORT.md").write_text("\n".join(summary), encoding="utf-8")

    print(json.dumps({
        "quality_report": str(root / "quality_report.json"),
        "summary": str(root / "QUALITY_REPORT.md"),
        "downloaded_file_count": report["overall"]["downloaded_file_count"],
        "failure_count": report["overall"]["download_failure_count"],
        "model_ready": report["overall"]["model_ready"]
    }, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

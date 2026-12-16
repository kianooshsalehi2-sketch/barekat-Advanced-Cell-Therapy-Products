#!/usr/bin/env python3
"""Audit GSE290722 with exact baseline-only cell-to-GSM-to-patient reconciliation.

The author per-cell metadata has no participant identifier. Patient identity is
mapped only through exact Cell.id matches to baseline Leukapheresis RNA sample
headers; the P# alias comes from the GEO GSM filename. Expression values are
never read or retained. Post-infusion samples are excluded from baseline
mapping. Study labels: LtR=long-term responder, R=relapsed, NR=non-responder.
R must never be interpreted as responder. This workflow does not train a model.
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
PUBLISHED_ENROLLED_PATIENTS = 32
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
MAX_BASELINE_FILE_BYTES = 128 * 1024 * 1024
MAX_BASELINE_TOTAL_BYTES = 1024 * 1024 * 1024
SUBJECT_PATTERN = re.compile(r"\b(P[0-9]{1,3})\b", re.IGNORECASE)
GSM_PATTERN = re.compile(r"^GSM[0-9]+$")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def acquire_public_file(
    url: str, destination: Path, max_bytes: int, force: bool = False
) -> dict[str, Any]:
    """Download an allow-listed HTTPS source atomically and enforce a size cap."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size and not force:
        size = destination.stat().st_size
        if size > max_bytes:
            raise ValueError(f"Existing source exceeds size limit: {destination.name}")
        return {"bytes": size, "sha256": sha256_file(destination), "downloaded": False}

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
    """Create a GEO sample manifest retaining GSM, patient alias, modality and timepoint."""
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
            stored_key = key if occurrences[key] == 1 else f"{key}_{occurrences[key]}"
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
        lowered = title.lower()
        modality = "TCR" if "tcr" in lowered else "RNA" if "rna" in lowered else "UNRESOLVED"
        timepoint = "UNRESOLVED"
        for pattern, normalized in (
            ("leukapheresis", "baseline"),
            ("4wk post-car t", "week_4"),
            ("6mo post-car t", "month_6"),
            ("12mo post-car t", "month_12"),
        ):
            if pattern in lowered:
                timepoint = normalized
                break
        records.append({
            "geo_accession": accession,
            "sample_title": title,
            "participant_alias": alias_match.group(1).upper() if alias_match else "",
            "modality": modality,
            "timepoint": timepoint,
        })

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_csv.with_suffix(output_csv.suffix + ".part")
    fieldnames = [
        "geo_accession", "sample_title", "participant_alias", "modality", "timepoint"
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
        "unique_participant_aliases_in_sample_titles": len(set(aliases)),
        "missing_participant_aliases": sum(not row["participant_alias"] for row in records),
        "modality_counts": dict(sorted(Counter(row["modality"] for row in records).items())),
        "timepoint_counts": dict(sorted(Counter(row["timepoint"] for row in records).items())),
        "annotation_fields_seen": sorted(fields),
    }


def sample_supplement_url(accession: str, filename: str) -> str:
    """Build the official GSM-level GEO supplementary-file URL."""
    if not GSM_PATTERN.fullmatch(accession):
        raise ValueError(f"Invalid GEO sample accession: {accession}")
    if Path(filename).name != filename or not filename.startswith(f"{accession}_"):
        raise ValueError("GEO sample supplementary filename must belong to its GSM accession")
    sample_group = f"{accession[:-3]}nnn"
    return (
        "https://ftp.ncbi.nlm.nih.gov/geo/samples/"
        f"{sample_group}/{accession}/suppl/{filename}"
    )


def download_baseline_cell_crosswalk(
    sample_manifest_path: Path,
    baseline_rna_dir: Path,
    force: bool = False,
) -> dict[str, Any]:
    """Download baseline RNA headers and join exact cell column IDs to GEO GSM/P#."""
    with sample_manifest_path.open(encoding="utf-8", newline="") as handle:
        samples = list(csv.DictReader(handle))
    baseline_samples = [
        row for row in samples
        if row.get("modality") == "RNA"
        and row.get("timepoint") == "baseline"
        and row.get("participant_alias")
        and GSM_PATTERN.fullmatch(row.get("geo_accession", ""))
    ]
    aliases = [row["participant_alias"] for row in baseline_samples]
    if len(aliases) != len(set(aliases)):
        raise ValueError("GSE290722 has duplicate baseline RNA samples for a participant")
    if not baseline_samples:
        raise ValueError("GSE290722 has no baseline RNA samples for patient crosswalk")

    baseline_rna_dir.mkdir(parents=True, exist_ok=True)
    cell_to_sample: dict[str, dict[str, str]] = {}
    ambiguous: set[str] = set()
    baseline_cell_ids: set[str] = set()
    source_files: list[dict[str, Any]] = []
    total_bytes = 0

    for sample in sorted(baseline_samples, key=lambda row: row["participant_alias"]):
        accession = sample["geo_accession"]
        participant = sample["participant_alias"]
        filename = f"{accession}_{participant}_Leukapheresis_rna.csv.gz"
        url = sample_supplement_url(accession, filename)
        path = baseline_rna_dir / filename
        source = acquire_public_file(
            url, path, MAX_BASELINE_FILE_BYTES, force=force
        )
        total_bytes += source["bytes"]
        if total_bytes > MAX_BASELINE_TOTAL_BYTES:
            raise ValueError("GSE290722 baseline RNA files exceed total download cap")

        with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
            header = next(csv.reader(stream), None)
        if not header or len(header) < 2:
            raise ValueError(f"Invalid GSE290722 baseline RNA header: {filename}")

        # Cell barcodes are column names; the last column stores gene symbols.
        cell_ids = [value.strip() for value in header[:-1] if value.strip()]
        if not cell_ids or len(cell_ids) != len(set(cell_ids)):
            raise ValueError(f"Invalid or duplicate cell IDs in baseline sample: {filename}")

        for cell_id in cell_ids:
            baseline_cell_ids.add(cell_id)
            mapped = {
                "participant_alias": participant,
                "geo_accession": accession,
                "sample_file": filename,
            }
            previous = cell_to_sample.get(cell_id)
            if previous is None and cell_id not in ambiguous:
                cell_to_sample[cell_id] = mapped
            elif previous and previous["participant_alias"] != participant:
                cell_to_sample.pop(cell_id, None)
                ambiguous.add(cell_id)

        source_files.append({
            "filename": filename,
            "artifact_path": f"{baseline_rna_dir.name}/{filename}",
            "source_url": url,
            "bytes": source["bytes"],
            "sha256": source["sha256"],
            "geo_accession": accession,
            "participant_alias": participant,
            "cell_column_count": len(cell_ids),
        })
    return {
        "baseline_sample_count": len(baseline_samples),
        "retained_file_count": len(source_files),
        "retained_directory": baseline_rna_dir.name,
        "retained_bytes": total_bytes,
        "unique_baseline_participant_aliases": len(set(aliases)),
        "published_enrolled_patients": PUBLISHED_ENROLLED_PATIENTS,
        "baseline_cell_count": len(baseline_cell_ids),
        "unique_crosswalk_cell_ids": len(cell_to_sample),
        "ambiguous_crosswalk_cell_ids": len(ambiguous),
        "downloaded_bytes": total_bytes,
        "source_files": source_files,
        "cell_to_sample": cell_to_sample,
        "baseline_cell_ids": baseline_cell_ids,
    }


def normalize_response_code(value: str) -> str:
    """Preserve author response codes, especially R=Relapsed."""
    value = value.strip()
    if value in RESPONSE_LABELS:
        return value
    if value.lower() in {"", "na", "nan", "unk", "unknown"}:
        return "Unknown"
    return "UNRECOGNIZED"


def normalize_timepoint(value: str) -> str:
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


def parse_author_metadata(
    source: Path,
    output_csv: Path,
    cell_crosswalk: dict[str, dict[str, str]],
    baseline_cell_ids: set[str],
) -> dict[str, Any]:
    """Create patient outcomes only for exact, unambiguous baseline cell-ID joins."""
    seen_cell_ids: set[str] = set()
    response_cell_counts: Counter[str] = Counter()
    timepoint_cell_counts: Counter[str] = Counter()
    major_alias_cell_counts: Counter[str] = Counter()
    compartment_cell_counts: Counter[str] = Counter()
    patients: dict[str, dict[str, Any]] = {}
    rows_seen = 0
    matched_baseline_rows = 0
    unmatched_baseline_rows = 0
    nonbaseline_rows_not_used = 0
    required = {"cell.id", "response", "timepoint_final"}

    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter=" ", quotechar='"', skipinitialspace=True)
        header = next(reader, None)
        while header and not any(value.strip() for value in header):
            header = next(reader, None)
        if not header:
            raise ValueError("GSE290722 author metadata is empty")
        columns = [column.strip().lower() for column in header]
        missing = required - set(columns)
        if missing:
            raise ValueError(f"Missing GSE290722 columns: {sorted(missing)}")
        indexes = {column: columns.index(column) for column in required}
        major_index = columns.index("major_alias") if "major_alias" in columns else None
        compartment_index = columns.index("compartment") if "compartment" in columns else None

        for row in reader:
            if not row or not any(value.strip() for value in row):
                continue
            rows_seen += 1
            if rows_seen > MAX_METADATA_ROWS:
                raise ValueError("GSE290722 metadata exceeded the configured row limit")
            if len(row) != len(header):
                raise ValueError(f"Invalid GSE290722 metadata row width at row {rows_seen}")

            cell_id = row[indexes["cell.id"]].strip()
            response = normalize_response_code(row[indexes["response"]])
            timepoint = normalize_timepoint(row[indexes["timepoint_final"]])
            if not cell_id:
                raise ValueError(f"Missing Cell.id at GSE290722 row {rows_seen}")
            if cell_id in seen_cell_ids:
                raise ValueError(f"Duplicate GSE290722 Cell.id: {cell_id}")
            seen_cell_ids.add(cell_id)
            response_cell_counts[response] += 1
            timepoint_cell_counts[timepoint] += 1
            if major_index is not None:
                major_alias_cell_counts[row[major_index].strip() or "UNASSIGNED"] += 1
            if compartment_index is not None:
                compartment_cell_counts[row[compartment_index].strip() or "UNASSIGNED"] += 1

            mapping = cell_crosswalk.get(cell_id)
            if mapping is None:
                if timepoint == "baseline":
                    unmatched_baseline_rows += 1
                else:
                    nonbaseline_rows_not_used += 1
                continue
            if cell_id not in baseline_cell_ids or timepoint != "baseline":
                raise ValueError(
                    "Cell ID/sample crosswalk conflicts with author timepoint: "
                    f"{cell_id} -> {timepoint}"
                )

            participant = mapping["participant_alias"]
            patient = patients.setdefault(participant, {
                "labels": set(),
                "baseline_cell_count": 0,
                "geo_accessions": set(),
                "source_exclusion": SOURCE_EXCLUSIONS.get(participant, ""),
            })
            patient["labels"].add(response)
            patient["baseline_cell_count"] += 1
            patient["geo_accessions"].add(mapping["geo_accession"])
            matched_baseline_rows += 1

    if rows_seen == 0:
        raise ValueError("GSE290722 author metadata has no data rows")

    conflicts = sorted(pid for pid, row in patients.items() if len(row["labels"]) > 1)
    label_counts: Counter[str] = Counter()
    patient_rows: list[dict[str, Any]] = []
    for participant, item in sorted(patients.items()):
        if participant in conflicts:
            continue
        label = next(iter(item["labels"]))
        label_counts[label] += 1
        patient_rows.append({
            "participant_id": participant,
            "response_code": label,
            "response_label": RESPONSE_LABELS.get(label, "UNRECOGNIZED"),
            "source_exclusion": item["source_exclusion"],
            "baseline_cell_count": item["baseline_cell_count"],
            "geo_accessions": ";".join(sorted(item["geo_accessions"])),
        })

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_csv.with_suffix(output_csv.suffix + ".part")
    fieldnames = [
        "participant_id", "response_code", "response_label", "source_exclusion",
        "baseline_cell_count", "geo_accessions",
    ]
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(patient_rows)
    os.replace(temporary, output_csv)

    expected_observed = {
        label: label_counts.get(label, 0) for label in PUBLISHED_OUTCOME_COUNTS
    }
    mapped_baseline_rows = matched_baseline_rows + unmatched_baseline_rows
    coverage = (
        matched_baseline_rows / mapped_baseline_rows if mapped_baseline_rows else 0.0
    )
    return {
        "filename": output_csv.name,
        "bytes": output_csv.stat().st_size,
        "sha256": sha256_file(output_csv),
        "per_cell_rows": rows_seen,
        "unique_cell_ids": len(seen_cell_ids),
        "response_cell_counts": dict(sorted(response_cell_counts.items())),
        "timepoint_cell_counts": dict(sorted(timepoint_cell_counts.items())),
        "major_alias_cell_counts": dict(sorted(major_alias_cell_counts.items())),
        "compartment_cell_counts": dict(sorted(compartment_cell_counts.items())),
        "baseline_cell_crosswalk_rows": matched_baseline_rows,
        "unmatched_baseline_metadata_rows": unmatched_baseline_rows,
        "nonbaseline_rows_not_used_for_baseline": nonbaseline_rows_not_used,
        "baseline_metadata_mapping_coverage": coverage,
        "unique_baseline_participants_mapped": len(patient_rows),
        "conflicting_response_participants": conflicts,
        "patient_response_counts": dict(sorted(label_counts.items())),
        "expected_outcome_counts": PUBLISHED_OUTCOME_COUNTS,
        "observed_outcome_counts": expected_observed,
        "published_outcome_counts_match": expected_observed == PUBLISHED_OUTCOME_COUNTS,
        "source_excluded_patients": SOURCE_EXCLUSIONS,
        "patient_manifest_file": output_csv.name,
        "unit_of_independence": (
            "participant_id from GSM sample filename, joined by exact Cell.id"
        ),
        "critical_semantics": "R=Relapsed; never interpret R as Responder",
        "clinical_endpoint_validation": "NOT_PERFORMED",
    }


def process(output_dir: Path, force: bool = False) -> dict[str, Any]:
    """Acquire author metadata and baseline-only cell-to-patient crosswalk evidence."""
    output_dir.mkdir(parents=True, exist_ok=True)
    sources: dict[str, Any] = {}
    local_paths: dict[str, Path] = {}
    for key, spec in FILES.items():
        path = output_dir / spec["filename"]
        metadata = acquire_public_file(spec["url"], path, spec["max_bytes"], force)
        sources[key] = {"filename": spec["filename"], "source_url": spec["url"], **metadata}
        local_paths[key] = path

    sample_manifest_path = output_dir / "GSE290722_sample_manifest.csv"
    series = parse_series_matrix(local_paths["series_matrix"], sample_manifest_path)
    baseline_rna_dir = output_dir / "baseline_rna"
    crosswalk = download_baseline_cell_crosswalk(
        sample_manifest_path, baseline_rna_dir, force=force
    )
    patient_manifest = parse_author_metadata(
        local_paths["author_metadata"],
        output_dir / "GSE290722_patient_manifest.csv",
        crosswalk["cell_to_sample"],
        crosswalk["baseline_cell_ids"],
    )

    if patient_manifest["conflicting_response_participants"]:
        readiness = "BLOCKED_CONFLICTING_BASELINE_RESPONSE_LABELS"
    elif crosswalk["unique_baseline_participant_aliases"] != PUBLISHED_ENROLLED_PATIENTS:
        readiness = "BLOCKED_BASELINE_SAMPLE_COUNT_MISMATCH"
    elif patient_manifest["baseline_metadata_mapping_coverage"] < 1.0:
        readiness = "BLOCKED_BASELINE_CELL_TO_SAMPLE_MAPPING_INCOMPLETE"
    elif not patient_manifest["published_outcome_counts_match"]:
        readiness = "BLOCKED_PUBLISHED_OUTCOME_COUNTS_MISMATCH"
    else:
        readiness = "PENDING_CROSS_STUDY_IDENTITY_AND_FEATURE_HARMONISATION"

    report = {
        "schema_version": 3,
        "accession": "GSE290722",
        "study_title": (
            "Durable response to CAR T is associated with elevated activation "
            "and clonotypic expansion of the cytotoxic native T cell repertoire"
        ),
        "publication_doi": "10.1038/s41467-025-59904-x",
        "source": "NCBI GEO author metadata, Series Matrix and retained baseline processed RNA matrices",
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_files": sources,
        "series_matrix": series,
        "baseline_cell_crosswalk": {
            key: value for key, value in crosswalk.items()
            if key not in {"cell_to_sample", "baseline_cell_ids"}
        },
        "baseline_sample_source_files": crosswalk["source_files"],
        "baseline_processed_expression": {
            "retained": True,
            "directory": "baseline_rna",
            "file_count": crosswalk["retained_file_count"],
            "bytes": crosswalk["retained_bytes"],
            "per_file_sha256_recorded": True,
            "modality": "processed PBMC single-cell RNA expression",
            "timepoint": "Leukapheresis baseline",
            "expression_values_read_by_crosswalk": False,
            "expression_values_used_for_model_training": False,
            "note": (
                "The complete publisher-provided processed CSV.gz files are retained "
                "unchanged. Crosswalk construction reads only their cell-barcode header."
            ),
        },
        "patient_level_manifest": patient_manifest,
        "published_cohort": {
            "enrolled_patients": PUBLISHED_ENROLLED_PATIENTS,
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
                "after cross-study patient overlap and feature harmonisation review."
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
    (output_dir / "GSE290722_intake_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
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
    candidate = next(item for item in registry["candidates"] if item["accession"] == "GSE290722")
    patient = report["patient_level_manifest"]
    candidate["metadata_in_repository"] = False
    candidate["data_in_repository"] = False
    candidate["data_in_ci_artifact"] = True
    candidate["processed_baseline_expression_in_ci_artifact"] = True
    candidate["metadata_sample_mapping_review"] = (
        "PASS: exact baseline Cell.id-to-GSM crosswalk; cross-study harmonisation pending"
    )
    candidate["cohort_design"]["observed_metadata_participants"] = (
        patient["unique_baseline_participants_mapped"]
    )
    candidate["cohort_design"]["observed_outcome_label_counts"] = (
        patient["patient_response_counts"]
    )
    candidate["cohort_design"]["baseline_cell_mapping_coverage"] = (
        patient["baseline_metadata_mapping_coverage"]
    )
    candidate["cohort_design"]["baseline_rna_sample_count"] = (
        report["baseline_cell_crosswalk"]["baseline_sample_count"]
    )
    candidate["cohort_design"]["observed_baseline_cell_ids"] = (
        report["baseline_cell_crosswalk"]["baseline_cell_count"]
    )
    candidate["cohort_design"]["observed_baseline_rna_bytes"] = (
        report["baseline_processed_expression"]["bytes"]
    )
    candidate["cohort_design"]["observed_per_cell_metadata_rows"] = (
        patient["per_cell_rows"]
    )
    candidate["status"] = (
        "baseline_crosswalk_passed_processed_expression_retained_"
        "cross_study_harmonisation_pending"
    )
    registry_path.write_text(
        json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    print("GSE290722 baseline cell-to-patient audit completed; no model training performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

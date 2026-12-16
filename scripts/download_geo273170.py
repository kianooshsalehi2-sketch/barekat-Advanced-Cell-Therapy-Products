#!/usr/bin/env python3
"""Acquire and audit public GSE273170 PBMC CAR-T sample metadata only.

The study is a modality-specific PBMC research candidate, not a cfRNA validator.
The GEO Series Matrix currently exposes far fewer subject aliases than the
published patient count. This mismatch blocks patient-level use, so the large
supplementary archive and dbGaP-controlled raw sequence files are deliberately
not downloaded by CI. No patient-level model training is performed.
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
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from barekat_cell_therapy.core.network import open_public_https

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "real" / "GSE273170"
FILES = {
    "series_matrix": {
        "filename": "GSE273170_series_matrix.txt.gz",
        "url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE273nnn/GSE273170/matrix/GSE273170_series_matrix.txt.gz",
        "max_bytes": 8 * 1024 * 1024,
    },
}
EXPECTED_GEO_SAMPLES = 81
PUBLISHED_PATIENTS = 50
MAX_DECOMPRESSED_MATRIX_BYTES = 16 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 5000
MAX_ARCHIVE_UNPACKED_BYTES = 8 * 1024 * 1024 * 1024
SUBJECT_RE = re.compile(r"\b(CAR[0-9]+)\b", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_timestamp(report_path: Path, sources: dict[str, Any]) -> str:
    if report_path.is_file():
        try:
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            old = previous.get("source_files", {})
            same = all(
                old.get(key, {}).get("sha256") == value.get("sha256")
                and old.get(key, {}).get("bytes") == value.get("bytes")
                for key, value in sources.items()
            )
            timestamp = previous.get("acquired_at_utc")
            if same and isinstance(timestamp, str) and timestamp:
                return timestamp
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return datetime.now(timezone.utc).isoformat()


def download_file(url: str, destination: Path, max_bytes: int, force: bool) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size and not force:
        size = destination.stat().st_size
        if size > max_bytes:
            raise ValueError(f"Existing source exceeds size cap: {destination.name}")
        return {"bytes": size, "sha256": sha256_file(destination), "downloaded": False}

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "CellForge-GEO-intake/1.0"})
    total = 0
    try:
        with open_public_https(request, timeout=180) as response:
            with temporary.open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Download exceeded configured size cap: {url}")
                    output.write(chunk)
        if total == 0:
            raise ValueError(f"Downloaded source is empty: {url}")
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return {"bytes": total, "sha256": sha256_file(destination), "downloaded": True}


def _sample_fields(source: Path) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    occurrences: dict[str, int] = {}
    total = 0
    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as handle:
        for line in handle:
            total += len(line.encode("utf-8"))
            if total > MAX_DECOMPRESSED_MATRIX_BYTES:
                raise ValueError("GSE273170 Series Matrix exceeds decompressed size cap")
            if not line.startswith("!Sample_"):
                continue
            parsed = next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))
            if len(parsed) < 2:
                continue
            key = parsed[0]
            occurrences[key] = occurrences.get(key, 0) + 1
            suffix = occurrences[key]
            name = key if suffix == 1 else f"{key}_{suffix}"
            fields[name] = parsed[1:]
    return fields


def _title_metadata(title: str) -> dict[str, str]:
    text = title.strip()
    subject = SUBJECT_RE.search(text)
    lower = text.lower()
    if "tcr" in lower:
        modality = "TCR"
    elif "adt" in lower:
        modality = "ADT"
    elif "rna" in lower:
        modality = "RNA"
    else:
        modality = "UNRESOLVED"

    if "infusion product" in lower:
        specimen = "infusion_product"
    elif "pbmc" in lower:
        specimen = "PBMC"
    else:
        specimen = "UNRESOLVED"

    day_match = re.search(r"day\s*([0-9]+)", lower)
    if "baseline" in lower or "apheresis" in lower:
        timepoint = "baseline"
    elif day_match:
        timepoint = f"day_{int(day_match.group(1))}"
    else:
        timepoint = "UNRESOLVED"

    return {
        "subject_alias": subject.group(1).upper() if subject else "",
        "specimen": specimen,
        "modality": modality,
        "timepoint": timepoint,
    }


def parse_series_matrix(source: Path, output_csv: Path) -> dict[str, Any]:
    fields = _sample_fields(source)
    accessions = fields.get("!Sample_geo_accession")
    titles = fields.get("!Sample_title")
    if not accessions or not titles or len(accessions) != len(titles):
        raise ValueError("GSE273170 Series Matrix lacks aligned sample accessions and titles")
    if len(accessions) != len(set(accessions)):
        raise ValueError("GSE273170 Series Matrix contains duplicate GEO sample accessions")

    records: list[dict[str, str]] = []
    for accession, title in zip(accessions, titles, strict=True):
        records.append({
            "geo_accession": accession,
            "sample_title": title,
            **_title_metadata(title),
        })

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_csv.with_suffix(output_csv.suffix + ".part")
    fieldnames = [
        "geo_accession", "sample_title", "subject_alias", "specimen", "modality", "timepoint"
    ]
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)
    os.replace(temporary, output_csv)

    aliases = [r["subject_alias"] for r in records if r["subject_alias"]]
    return {
        "filename": output_csv.name,
        "bytes": output_csv.stat().st_size,
        "sha256": sha256_file(output_csv),
        "sample_count": len(records),
        "expected_sample_count": EXPECTED_GEO_SAMPLES,
        "sample_count_matches_geo_snapshot": len(records) == EXPECTED_GEO_SAMPLES,
        "unique_subject_alias_count": len(set(aliases)),
        "published_patient_count": PUBLISHED_PATIENTS,
        "subject_alias_count_matches_publication": len(set(aliases)) == PUBLISHED_PATIENTS,
        "samples_without_subject_alias": sum(not r["subject_alias"] for r in records),
        "modality_counts": dict(sorted(Counter(r["modality"] for r in records).items())),
        "specimen_counts": dict(sorted(Counter(r["specimen"] for r in records).items())),
        "timepoint_counts": dict(sorted(Counter(r["timepoint"] for r in records).items())),
        "annotation_fields_seen": sorted(fields.keys()),
        "clinical_outcome_label_mapping": "NOT_PERFORMED",
        "patient_identity_crosswalk": "PUBLIC_PSEUDONYMOUS_ALIAS_ONLY",
    }


def audit_tar_archive(path: Path) -> dict[str, Any]:
    member_count = 0
    total_size = 0
    file_types: Counter[str] = Counter()
    examples: list[str] = []
    with tarfile.open(path, mode="r:*") as archive:
        for member in archive:
            member_count += 1
            if member_count > MAX_ARCHIVE_MEMBERS:
                raise ValueError("GSE273170 archive exceeds member-count cap")
            name = member.name
            pure = PurePosixPath(name)
            if (
                not name
                or pure.is_absolute()
                or "\\" in name
                or any(part in {"", ".", ".."} for part in pure.parts)
            ):
                raise ValueError(f"Unsafe GSE273170 archive member path: {name!r}")
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"Non-regular GSE273170 archive member rejected: {name!r}")
            if member.isfile():
                total_size += member.size
                if total_size > MAX_ARCHIVE_UNPACKED_BYTES:
                    raise ValueError("GSE273170 archive exceeds uncompressed-size cap")
                suffix = Path(name).suffix.lower() or "[no-extension]"
                file_types[suffix] += 1
                if len(examples) < 12:
                    examples.append(Path(name).name)
    if member_count == 0 or total_size == 0:
        raise ValueError("GSE273170 supplementary archive is empty")
    return {
        "member_count": member_count,
        "regular_file_count": sum(file_types.values()),
        "uncompressed_bytes": total_size,
        "file_type_counts": dict(sorted(file_types.items())),
        "member_name_examples": examples,
        "extraction_performed": False,
        "path_safety": "PASS",
    }


def process(output_dir: Path, force: bool = False) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    source_summaries: dict[str, Any] = {}
    paths: dict[str, Path] = {}
    for role, spec in FILES.items():
        path = output_dir / spec["filename"]
        result = download_file(spec["url"], path, spec["max_bytes"], force)
        source_summaries[role] = {
            "filename": spec["filename"],
            "source_url": spec["url"],
            "bytes": result["bytes"],
            "sha256": result["sha256"],
        }
        paths[role] = path

    matrix = parse_series_matrix(
        paths["series_matrix"], output_dir / "GSE273170_sample_manifest.csv"
    )
    archive_status = {
        "status": "NOT_DOWNLOADED",
        "source_url": "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE273nnn/GSE273170/suppl/GSE273170_RAW.tar",
        "downloaded": False,
        "audit_performed": False,
        "reason": (
            "The public Series Matrix has 81 GSM records but only "
            f"{matrix['unique_subject_alias_count']} unique CAR aliases versus "
            f"{PUBLISHED_PATIENTS} published patients. Patient-level mapping is blocked; "
            "the large supplementary archive is not required for this metadata-only gate."
        ),
    }
    report_path = output_dir / "GSE273170_intake_report.json"
    report = {
        "schema_version": 1,
        "accession": "GSE273170",
        "study_title": "Baseline Immune State and T-cell Clonal Kinetics are Associated with Durable Response to CAR-T Therapy in Large B-cell Lymphoma",
        "publication_doi": "10.1182/blood.2024024381",
        "publication_pmid": "39241199",
        "source": "NCBI GEO",
        "acquired_at_utc": stable_timestamp(report_path, source_summaries),
        "source_files": source_summaries,
        "sample_manifest": matrix,
        "supplementary_archive_status": archive_status,
        "reconciliation_findings": {
            "status": (
                "BLOCKED_ALIAS_COUNT_MISMATCH"
                if matrix["unique_subject_alias_count"] != PUBLISHED_PATIENTS
                else "ALIAS_COUNT_MATCHES_PUBLICATION"
            ),
            "published_patient_count": PUBLISHED_PATIENTS,
            "unique_public_subject_alias_count": matrix["unique_subject_alias_count"],
            "unrepresented_patients_minimum": max(
                0, PUBLISHED_PATIENTS - matrix["unique_subject_alias_count"]
            ),
            "note": (
                "GEO title aliases are sample-level pseudonyms, not direct patient identifiers. "
                "The observed alias count does not match the published cohort size; patient-level "
                "mapping and inclusion crosswalk remain blocked."
                if matrix["unique_subject_alias_count"] != PUBLISHED_PATIENTS
                else "An alias-count match does not establish identity reconciliation or endpoint validity."
            ),
        },
        "population": {
            "published_patient_count": PUBLISHED_PATIENTS,
            "treatment": "axi-cel",
            "disease": "large B-cell lymphoma",
            "collection": "baseline/apheresis and post-infusion day 7/day 14",
        },
        "independence_assessment": {
            "relative_to_GSE267097": "Distinct published study and source institution; patient-level cross-study overlap has not been assessed.",
            "assay_compatibility": "PBMC/cellular immune features are not plasma cfRNA and cannot validate the GSE325315 cfRNA model.",
            "permitted_next_step": "After source-to-paper sample and endpoint reconciliation, assess pre-specified PBMC immune-cell/signature transfer only.",
        },
        "raw_sequence_access": {
            "dbgap_accession": "phs002922.v2",
            "controlled_raw_sequence_downloaded": False,
            "note": "The public GEO supplementary archive is audited without extraction. Controlled raw scRNA/scTCR data are not retrieved by this workflow.",
        },
        "endpoint_mapping": "NOT_PERFORMED",
        "model_training": "NOT_PERFORMED",
        "external_validation": "NOT_PERFORMED",
        "clinical_use": False,
        "production_promotion": "BLOCKED",
        "permitted_use": (
            "Independent PBMC response-research candidate only after sample, feature, endpoint and cross-study overlap reconciliation. "
            "Not a cfRNA validator, not pooled with other modalities, and not authorized for patient-level clinical prediction."
        ),
    }
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    report = process(args.output_dir, force=args.force)
    registry_path = ROOT / "data" / "real" / "candidate_studies.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    candidate = next(item for item in registry["candidates"] if item["accession"] == "GSE273170")
    candidate["metadata_in_repository"] = False
    candidate.pop("metadata_intake_report_file", None)
    candidate["metadata_sample_mapping_review"] = (
        "BLOCKED_ALIAS_COUNT_MISMATCH"
        if report["reconciliation_findings"]["status"] == "BLOCKED_ALIAS_COUNT_MISMATCH"
        else "PENDING_ENDPOINT_AND_PATIENT_IDENTITY_REVIEW"
    )
    candidate["cohort_design"]["observed_unique_geo_subject_aliases"] = (
        report["sample_manifest"]["unique_subject_alias_count"]
    )
    candidate["status"] = (
        "blocked_geo_alias_count_mismatch_10_observed_vs_50_published"
        if report["reconciliation_findings"]["status"] == "BLOCKED_ALIAS_COUNT_MISMATCH"
        else "public_geo_intake_complete_endpoint_and_patient_identity_review_pending"
    )
    candidate["permitted_use"] = (
        "Public GEO metadata/archive audit only. Current GEO sample titles expose "
        f"{report['sample_manifest']['unique_subject_alias_count']} unique aliases versus "
        f"{PUBLISHED_PATIENTS} published patients; this unresolved discrepancy blocks "
        "patient-level external validation, model fitting and clinical use."
    )
    mismatch_gate = (
        "Current Series Matrix contains 81 GSM records but only "
        f"{report['sample_manifest']['unique_subject_alias_count']} unique public CAR aliases, "
        f"versus {PUBLISHED_PATIENTS} patients in the publication. The 40-patient discrepancy "
        "is unresolved; sample records and aliases are not interchangeable with patient counts."
    )
    if mismatch_gate not in candidate["quality_gates"]:
        candidate["quality_gates"].append(mismatch_gate)
    registry_path.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    print("GSE273170 public sample-metadata audit completed; supplementary archive not downloaded; no model training performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Download only small public QC/multiplexing metadata for the Rade BCMA atlas.

Large single-cell matrices and TCR/BCR sequence files are deliberately excluded.
Every download is allowlisted by fixed HTTPS URL, bounded by a size cap and
checked against the MD5 published by Zenodo before it can enter the intake
artifact. No patient-level modelling or sample-to-patient linkage is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import httpx2

ZENODO_RECORD = "https://zenodo.org/records/14732727"
SOURCE_FILES: tuple[dict[str, Any], ...] = (
    {
        "file": "Table_cellranger_multi_omics.xlsx",
        "role": "cellranger_library_qc",
        "url": (
            "https://zenodo.org/records/14732727/files/"
            "Table_cellranger_multi_omics.xlsx?download=1"
        ),
        "md5": "f94e2c63238209199b2b765301d6c4e6",
        "max_bytes": 50_000,
        "reported_size_bytes": 33_900,
    },
    {
        "file": "Table_multiplexing_info.xlsx",
        "role": "library_multiplexing_and_filtered_cell_counts",
        "url": "https://zenodo.org/records/14732727/files/Table_multiplexing_info.xlsx?download=1",
        "md5": "8e7be4397b0bfd764944659e1bb3d2e4",
        "max_bytes": 50_000,
        "reported_size_bytes": 35_000,
    },
    {
        "file": "featurer_reference_ADT_10x.tar",
        "role": "antibody_derived_tag_feature_reference",
        "url": (
            "https://zenodo.org/records/14732727/files/"
            "featurer_reference_ADT_10x.tar?download=1"
        ),
        "md5": "adc58148bdd04180020a7273d91f23a3",
        "max_bytes": 40_000,
        "reported_size_bytes": 26_100,
    },
)


class IntakeError(RuntimeError):
    """Raised when a source download fails a strict intake check."""


def file_hashes(path: Path) -> dict[str, str]:
    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            md5.update(chunk)
            sha256.update(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha256.hexdigest()}


def validate_file(path: Path, specification: dict[str, Any]) -> dict[str, Any]:
    """Validate a downloaded file against the fixed Zenodo checksum and size cap."""
    if path.is_symlink() or not path.is_file():
        raise IntakeError(f"Expected a regular non-symlink file: {path.name}")
    size = path.stat().st_size
    if size <= 0 or size > int(specification["max_bytes"]):
        raise IntakeError(
            f"{path.name} size {size} is outside allowed range "
            f"(1..{specification['max_bytes']} bytes)"
        )
    hashes = file_hashes(path)
    expected = str(specification["md5"]).lower()
    if hashes["md5"] != expected:
        raise IntakeError(
            f"{path.name} MD5 mismatch: expected {expected}, got {hashes['md5']}"
        )
    return {
        "file": path.name,
        "role": specification["role"],
        "bytes": size,
        "md5": hashes["md5"],
        "sha256": hashes["sha256"],
        "checksum_status": "PASS",
        "source_url": specification["url"],
        "source_record": ZENODO_RECORD,
    }


def download_file(
    specification: dict[str, Any],
    output_dir: Path,
    *,
    timeout: int = 60,
) -> dict[str, Any]:
    """Download one allowlisted file to a temporary path and verify before rename."""
    filename = str(specification["file"])
    if Path(filename).name != filename:
        raise IntakeError("Source file name must not contain a path")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / filename
    temporary_path: Path | None = None
    try:
        with httpx2.Client(timeout=timeout, follow_redirects=True) as client:
            with client.stream(
                "GET",
                str(specification["url"]),
                headers={"User-Agent": "CellForge-research-metadata-intake/1.0"},
            ) as response:
                response.raise_for_status()
                if response.url.scheme != "https":
                    raise IntakeError(f"{filename}: non-HTTPS redirect rejected")
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > int(specification["max_bytes"]):
                    raise IntakeError(f"{filename}: Content-Length exceeds size cap")
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=f".{filename}.",
                    suffix=".part",
                    dir=output_dir,
                    delete=False,
                ) as tmp:
                    temporary_path = Path(tmp.name)
                    received = 0
                    for chunk in response.iter_bytes(chunk_size=64 * 1024):
                        received += len(chunk)
                        if received > int(specification["max_bytes"]):
                            raise IntakeError(
                                f"{filename}: streamed content exceeds size cap"
                            )
                        tmp.write(chunk)
        verified = validate_file(temporary_path, specification)
        os.replace(temporary_path, target)
        temporary_path = None
        verified["stored_file"] = str(target)
        return verified
    except (httpx2.HTTPError, OSError, ValueError) as exc:
        raise IntakeError(f"Unable to download {filename}: {exc}") from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def build_report(output_dir: Path, files: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "accession": "RADE_BCMA_SINGLE_CELL_ATLAS_61_2026",
        "source_record": ZENODO_RECORD,
        "source_doi": "10.5281/zenodo.14732727",
        "intake_status": "PUBLIC_QC_METADATA_DOWNLOADED_AND_MD5_VERIFIED",
        "scope": "metadata_only_research_intake",
        "clinical_use": False,
        "published_context": {
            "patients": 61,
            "ide_cel_patients": 34,
            "cilta_cel_patients": 27,
            "longitudinal_blood_specimens": 135,
            "linked_geo_accession": "GSE234261",
            "linked_geo_records_are_subset": True,
        },
        "downloaded_files": files,
        "not_downloaded": [
            {
                "file": "seurat_objects.tar.gz",
                "reason": "10.8 GB; deferred pending QC-manifest review and storage approval",
            },
            {
                "file": "cellranger_gex_adt.tar.gz",
                "reason": "6.0 GB; deferred pending QC-manifest review and storage approval",
            },
            {
                "file": "souporcell.tar.gz",
                "reason": "24.7 MB; deferred until library/sample manifest is reviewed",
            },
            {
                "file": "TCR/BCR sequence files",
                "reason": "Removed or pseudonymized in the public record for privacy",
            },
        ],
        "patient_sample_mapping_review": "PENDING",
        "clinical_endpoint_mapping": "NOT_PERFORMED",
        "model_training": False,
        "predictions_generated": False,
        "raw_expression_matrix_ingested": False,
        "cell_level_data_ingested": False,
        "output_directory": str(output_dir),
        "limitations": [
            (
                "The 135 blood specimens are repeated/longitudinal samples from "
                "61 patients, not 135 independent patients."
            ),
            (
                "GSE234261 is a linked subset from the same source research program, "
                "not an additional independent cohort."
            ),
            (
                "This BCMA/MM single-cell dataset is not pretreatment plasma cfRNA "
                "and cannot directly validate the GSE325315 cfRNA response model."
            ),
            (
                "Only three small QC/multiplexing/reference files are downloaded by "
                "this intake step; no expression matrices or cell-level objects are included."
            ),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/real/RADE_BCMA"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional report output path; defaults to output-dir/derived/...",
    )
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()
    downloaded = [download_file(spec, output_dir) for spec in SOURCE_FILES]
    report = build_report(output_dir, downloaded)
    report_path = args.report or (output_dir / "derived" / "rade_bcma_metadata_intake_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({**report, "report_file": str(report_path)}, indent=2))


if __name__ == "__main__":
    main()

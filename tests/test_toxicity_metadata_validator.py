from __future__ import annotations

import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_toxicity_metadata import validate_all  # noqa: E402


def _write_source_and_extract(
    folder: Path,
    source_name: str,
    extract_name: str,
    rows: int = 2,
    header: list[str] | None = None,
    delimiter: str = ",",
) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / source_name
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        source_header = header or ["sample_id", "group"]
        writer.writerow(source_header)
        for index in range(rows):
            row = [f"S{index + 1}"] + ["metadata-only"] * (len(source_header) - 1)
            writer.writerow(row)
    extract = folder / extract_name
    with gzip.open(source, "rt", encoding="utf-8", newline="") as inp, extract.open(
        "w", encoding="utf-8", newline=""
    ) as out:
        out.write(inp.read())
    with extract.open("r", encoding="utf-8", newline="") as handle:
        parsed = list(csv.DictReader(handle, delimiter=delimiter))
    return {
        "source_filename": source.name,
        "source_bytes": source.stat().st_size,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "metadata_extract": {
            "filename": extract.name,
            "bytes": extract.stat().st_size,
            "sha256": hashlib.sha256(extract.read_bytes()).hexdigest(),
            "row_count": len(parsed),
            "column_count": len(source_header),
            "delimiter": delimiter,
            "columns": [
                column if column.strip() else ("source_row_id" if index == 0 else column)
                for index, column in enumerate(source_header)
            ],
        },
    }


def _write_report(folder: Path, accession: str, files: dict) -> None:
    report = {
        "schema_version": 1,
        "accession": accession,
        "scope": "public_sample_metadata_only",
        "patient_level_endpoint_mapping": "NOT_PERFORMED",
        "clinical_event_label_mapping": "NOT_PERFORMED",
        "model_training": "NOT_PERFORMED",
        "external_validation": "NOT_PERFORMED",
        "clinical_use": False,
        "files": files,
    }
    (folder / "metadata_intake_report.json").write_text(
        json.dumps(report), encoding="utf-8"
    )


def test_metadata_validator_accepts_complete_metadata_only_cohorts(tmp_path: Path) -> None:
    data_root = tmp_path / "data" / "real"
    gse269 = data_root / "GSE269379"
    gse216 = data_root / "GSE216005"

    files_269 = {
        "sample_metadata": _write_source_and_extract(
            gse269,
            "GSE269379_metadata.csv.gz",
            "GSE269379_metadata.csv",
            rows=5,
            header=["", "sample_id", "group"],
        ),
        "pool_1": _write_source_and_extract(
            gse269,
            "GSE269379_IIH_pool1_sample_ID.csv.gz",
            "GSE269379_IIH_pool1_sample_ID.csv",
            rows=3,
            header=["cell", "donor_id"],
            delimiter="\t",
        ),
    }
    files_216 = {
        "series_matrix": _write_source_and_extract(
            gse216,
            "GSE216005_series_matrix.txt.gz",
            "GSE216005_sample_metadata.csv",
            rows=22,
        )
    }
    # The GSE216005 validator expects the matrix-specific sample_count key.
    files_216["series_matrix"]["metadata_extract"]["sample_count"] = 22

    _write_report(gse269, "GSE269379", files_269)
    _write_report(gse216, "GSE216005", files_216)

    candidates = []
    for accession in ("GSE269379", "GSE216005"):
        candidates.append(
            {
                "accession": accession,
                "metadata_in_repository": True,
                "metadata_sample_mapping_review": "PENDING",
                "metadata_intake_report_file": (
                    Path("data") / "real" / accession / "metadata_intake_report.json"
                ).as_posix(),
            }
        )
    (data_root / "candidate_studies.json").write_text(
        json.dumps({"candidates": candidates}), encoding="utf-8"
    )

    result = validate_all(data_root)

    assert result["status"] == "PASS"
    assert result["clinical_use"] is False
    assert {item["accession"] for item in result["cohorts"]} == {
        "GSE269379",
        "GSE216005",
    }


def test_metadata_validator_rejects_source_checksum_mismatch(tmp_path: Path) -> None:
    data_root = tmp_path / "data" / "real"
    gse269 = data_root / "GSE269379"
    gse216 = data_root / "GSE216005"
    file269 = _write_source_and_extract(gse269, "source.csv.gz", "source.csv")
    file216 = _write_source_and_extract(
        gse216, "series_matrix.txt.gz", "sample_metadata.csv", rows=22
    )
    file216["metadata_extract"]["sample_count"] = 22
    _write_report(gse269, "GSE269379", {"metadata": file269})
    _write_report(gse216, "GSE216005", {"series_matrix": file216})

    file_path = gse269 / "source.csv.gz"
    file_path.write_bytes(b"modified source")
    candidates = [
        {
            "accession": accession,
            "metadata_in_repository": True,
            "metadata_sample_mapping_review": "PENDING",
            "metadata_intake_report_file": f"data/real/{accession}/metadata_intake_report.json",
        }
        for accession in ("GSE269379", "GSE216005")
    ]
    (data_root / "candidate_studies.json").write_text(
        json.dumps({"candidates": candidates}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        validate_all(data_root)


def test_metadata_validator_rejects_clinical_label_mapping_claim(tmp_path: Path) -> None:
    data_root = tmp_path / "data" / "real"
    gse269 = data_root / "GSE269379"
    gse216 = data_root / "GSE216005"
    file269 = _write_source_and_extract(gse269, "source.csv.gz", "source.csv")
    file216 = _write_source_and_extract(
        gse216, "series_matrix.txt.gz", "sample_metadata.csv", rows=22
    )
    file216["metadata_extract"]["sample_count"] = 22
    _write_report(gse269, "GSE269379", {"metadata": file269})
    _write_report(gse216, "GSE216005", {"series_matrix": file216})
    report = json.loads((gse269 / "metadata_intake_report.json").read_text())
    report["patient_level_endpoint_mapping"] = "COMPLETE"
    (gse269 / "metadata_intake_report.json").write_text(
        json.dumps(report), encoding="utf-8"
    )
    candidates = [
        {
            "accession": accession,
            "metadata_in_repository": True,
            "metadata_sample_mapping_review": "PENDING",
            "metadata_intake_report_file": f"data/real/{accession}/metadata_intake_report.json",
        }
        for accession in ("GSE269379", "GSE216005")
    ]
    (data_root / "candidate_studies.json").write_text(
        json.dumps({"candidates": candidates}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="patient mapping"):
        validate_all(data_root)


def test_metadata_validator_rejects_series_matrix_declared_sample_count_mismatch(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data" / "real"
    gse269 = data_root / "GSE269379"
    gse216 = data_root / "GSE216005"

    file269 = _write_source_and_extract(
        gse269, "source.csv.gz", "source.csv", rows=2
    )
    file216 = _write_source_and_extract(
        gse216, "series_matrix.txt.gz", "sample_metadata.csv", rows=21
    )
    # Simulate a stale/wrong Series Matrix report that claims 22 samples.
    file216["metadata_extract"]["sample_count"] = 22

    _write_report(gse269, "GSE269379", {"metadata": file269})
    _write_report(gse216, "GSE216005", {"series_matrix": file216})
    candidates = [
        {
            "accession": accession,
            "metadata_in_repository": True,
            "metadata_sample_mapping_review": "PENDING",
            "metadata_intake_report_file": (
                f"data/real/{accession}/metadata_intake_report.json"
            ),
        }
        for accession in ("GSE269379", "GSE216005")
    ]
    (data_root / "candidate_studies.json").write_text(
        json.dumps({"candidates": candidates}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="report declares 22 records.*contains 21"):
        validate_all(data_root)


def test_metadata_validator_rejects_tsv_when_delimiter_metadata_is_wrong(
    tmp_path: Path,
) -> None:
    data_root = tmp_path / "data" / "real"
    gse269 = data_root / "GSE269379"
    gse216 = data_root / "GSE216005"
    tsv = _write_source_and_extract(
        gse269,
        "pool.tsv.gz",
        "pool.tsv",
        rows=2,
        header=["cell", "donor_id"],
        delimiter="\t",
    )
    matrix = _write_source_and_extract(
        gse216, "series_matrix.txt.gz", "sample_metadata.csv", rows=22
    )
    matrix["metadata_extract"]["sample_count"] = 22
    _write_report(gse269, "GSE269379", {"pool_1_sample_mapping": tsv})
    _write_report(gse216, "GSE216005", {"series_matrix": matrix})
    candidates = [
        {
            "accession": accession,
            "metadata_in_repository": True,
            "metadata_sample_mapping_review": "PENDING",
            "metadata_intake_report_file": (
                f"data/real/{accession}/metadata_intake_report.json"
            ),
        }
        for accession in ("GSE269379", "GSE216005")
    ]
    (data_root / "candidate_studies.json").write_text(
        json.dumps({"candidates": candidates}), encoding="utf-8"
    )
    report = json.loads((gse269 / "metadata_intake_report.json").read_text())
    report["files"]["pool_1_sample_mapping"]["metadata_extract"]["delimiter"] = ","
    (gse269 / "metadata_intake_report.json").write_text(
        json.dumps(report), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="report declares 2 columns.*contains 1"):
        validate_all(data_root)

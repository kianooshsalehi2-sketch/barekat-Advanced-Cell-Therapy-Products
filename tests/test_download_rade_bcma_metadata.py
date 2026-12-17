"""Tests for the checksum-gated Rade BCMA metadata-only intake."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from download_rade_bcma_metadata import (  # noqa: E402
    IntakeError,
    SOURCE_FILES,
    build_report,
    validate_file,
)


def test_source_manifest_contains_only_small_allowlisted_metadata_files():
    assert {item["file"] for item in SOURCE_FILES} == {
        "Table_cellranger_multi_omics.xlsx",
        "Table_multiplexing_info.xlsx",
        "featurer_reference_ADT_10x.tar",
    }
    assert all(
        item["url"].startswith("https://zenodo.org/records/14732727/files/")
        for item in SOURCE_FILES
    )
    assert all(item["max_bytes"] <= 50_000 for item in SOURCE_FILES)


def test_validate_file_accepts_exact_zenodo_md5_and_emits_sha256(tmp_path: Path):
    path = tmp_path / "source.xlsx"
    content = b"small public test metadata"
    path.write_bytes(content)
    spec = {
        "file": path.name,
        "role": "test_metadata",
        "md5": hashlib.md5(content, usedforsecurity=False).hexdigest(),
        "max_bytes": 1000,
        "url": "https://zenodo.org/records/14732727/files/source.xlsx?download=1",
    }

    report = validate_file(path, spec)

    assert report["checksum_status"] == "PASS"
    assert report["md5"] == spec["md5"]
    assert report["sha256"] == hashlib.sha256(content).hexdigest()
    assert report["bytes"] == len(content)


def test_validate_file_rejects_md5_mismatch(tmp_path: Path):
    path = tmp_path / "source.xlsx"
    path.write_bytes(b"content with wrong hash")
    spec = {
        "file": path.name,
        "role": "test_metadata",
        "md5": "00000000000000000000000000000000",
        "max_bytes": 1000,
        "url": "https://zenodo.org/records/14732727/files/source.xlsx?download=1",
    }

    with pytest.raises(IntakeError, match="MD5 mismatch"):
        validate_file(path, spec)


def test_validate_file_rejects_oversized_download(tmp_path: Path):
    path = tmp_path / "source.xlsx"
    path.write_bytes(b"x" * 1001)
    spec = {
        "file": path.name,
        "role": "test_metadata",
        "md5": hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest(),
        "max_bytes": 1000,
        "url": "https://zenodo.org/records/14732727/files/source.xlsx?download=1",
    }

    with pytest.raises(IntakeError, match="size"):
        validate_file(path, spec)


def test_validate_file_rejects_symlink(tmp_path: Path):
    target = tmp_path / "real.xlsx"
    target.write_bytes(b"small file")
    link = tmp_path / "link.xlsx"
    link.symlink_to(target)
    spec = {
        "file": link.name,
        "role": "test_metadata",
        "md5": hashlib.md5(target.read_bytes(), usedforsecurity=False).hexdigest(),
        "max_bytes": 1000,
        "url": "https://zenodo.org/records/14732727/files/link.xlsx?download=1",
    }

    with pytest.raises(IntakeError, match="non-symlink"):
        validate_file(link, spec)


def test_report_preserves_61_patient_135_specimen_and_modality_boundaries(tmp_path: Path):
    report = build_report(
        tmp_path,
        [
            {
                "file": "metadata.xlsx",
                "role": "test",
                "bytes": 100,
                "md5": "a" * 32,
                "sha256": "b" * 64,
                "checksum_status": "PASS",
                "source_url": "https://zenodo.org/records/14732727/files/metadata.xlsx",
                "source_record": "https://zenodo.org/records/14732727",
            }
        ],
    )

    assert report["published_context"]["patients"] == 61
    assert report["published_context"]["longitudinal_blood_specimens"] == 135
    assert report["patient_sample_mapping_review"] == "PENDING"
    assert report["raw_expression_matrix_ingested"] is False
    assert report["model_training"] is False
    assert any("not pretreatment plasma cfrna" in item.lower() for item in report["limitations"])

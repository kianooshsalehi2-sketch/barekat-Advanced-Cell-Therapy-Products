from __future__ import annotations

import csv
import gzip
import io
import tarfile

import pytest

from scripts.download_geo273170 import audit_tar_archive, parse_series_matrix


def _write_matrix(path):
    body = (
        "!Sample_geo_accession\tGSM0001\tGSM0002\n"
        "!Sample_title\tPBMCs, RNA, Baseline, CAR116\tInfusion product, TCR, CAR122\n"
        "!Sample_characteristics_ch1\tresponse: CR\tresponse: PR\n"
        "!Sample_characteristics_ch1\tproduct: axi-cel\tproduct: axi-cel\n"
        "!Sample_contact_email\tprivate@example.org\tprivate@example.org\n"
    )
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write(body)


def test_series_matrix_parser_creates_minimized_modality_manifest(tmp_path):
    source = tmp_path / "GSE273170_series_matrix.txt.gz"
    output = tmp_path / "GSE273170_sample_manifest.csv"
    _write_matrix(source)

    report = parse_series_matrix(source, output)

    assert report["sample_count"] == 2
    assert report["unique_subject_alias_count"] == 2
    assert report["modality_counts"] == {"RNA": 1, "TCR": 1}
    assert report["specimen_counts"] == {"PBMC": 1, "infusion_product": 1}
    assert report["timepoint_counts"] == {"UNRESOLVED": 1, "baseline": 1}
    assert report["clinical_outcome_label_mapping"] == "NOT_PERFORMED"
    # The current public Series Matrix has 10 aliases, not the 50 reported patients.
    # This discrepancy must block model readiness rather than be hidden by sample count.
    assert report["published_patient_count"] == 50
    assert report["unique_subject_alias_count"] == 10
    assert report["subject_alias_count_matches_publication"] is False
    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["subject_alias"] == "CAR116"
    assert rows[1]["subject_alias"] == "CAR122"
    assert "private@example.org" not in output.read_text(encoding="utf-8")


def test_series_matrix_rejects_duplicate_geo_accessions(tmp_path):
    source = tmp_path / "duplicate.txt.gz"
    with gzip.open(source, "wt", encoding="utf-8") as handle:
        handle.write(
            "!Sample_geo_accession\tGSM0001\tGSM0001\n"
            "!Sample_title\tPBMC RNA Baseline CAR116\tPBMC RNA Baseline CAR116\n"
        )
    with pytest.raises(ValueError, match="duplicate GEO"):
        parse_series_matrix(source, tmp_path / "out.csv")


def test_archive_audit_checks_without_extracting(tmp_path):
    archive_path = tmp_path / "small.tar"
    payload = b"public matrix fixture"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("sample/GSM0001_matrix.txt")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

    report = audit_tar_archive(archive_path)

    assert report["member_count"] == 1
    assert report["extraction_performed"] is False
    assert report["path_safety"] == "PASS"


def test_archive_audit_rejects_path_traversal(tmp_path):
    archive_path = tmp_path / "unsafe.tar"
    payload = b"unsafe"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("../outside.txt")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

    with pytest.raises(ValueError, match="Unsafe"):
        audit_tar_archive(archive_path)


def test_archive_audit_rejects_symlink_members(tmp_path):
    archive_path = tmp_path / "symlink.tar"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("sample/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../outside"
        archive.addfile(info)

    with pytest.raises(ValueError, match="Non-regular"):
        audit_tar_archive(archive_path)

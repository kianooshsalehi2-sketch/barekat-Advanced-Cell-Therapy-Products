from __future__ import annotations

import csv
import gzip
import io
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from download_geo200296 import (  # noqa: E402
    extract_raw_crs_annotations,
    extract_rcc_archive,
    read_series_matrix,
    write_metadata_csv,
)


def _write_series_matrix(path: Path) -> None:
    content = (
        "!Sample_geo_accession\tGSM0001\tGSM0002\n"
        "!Sample_title\tProduct 1\tProduct 2\n"
        "!Sample_characteristics_ch1\tCRS grade: 2\tCRS grade: 0\n"
        "!Sample_characteristics_ch1\tproduct: CD22\tproduct: CD22\n"
        "!series_matrix_table_begin\n"
    )
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write(content)


def _write_rcc_tar(path: Path, accessions: list[str]) -> None:
    with tarfile.open(path, "w") as archive:
        for accession in accessions:
            payload = gzip.compress(
                f"FileVersion\t1.0\nSampleID\t{accession}\n".encode("utf-8")
            )
            info = tarfile.TarInfo(f"{accession}_sample.RCC.gz")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))


def test_series_matrix_preserves_repeated_characteristics(tmp_path: Path) -> None:
    source = tmp_path / "series_matrix.txt.gz"
    output = tmp_path / "sample_metadata.csv"
    _write_series_matrix(source)

    ids, records, fields = read_series_matrix(source)
    write_metadata_csv(records, fields, output)

    assert ids == ["GSM0001", "GSM0002"]
    assert "!Sample_characteristics_ch1_2" in fields
    assert records[0]["!Sample_characteristics_ch1"] == "CRS grade: 2"
    assert records[1]["!Sample_characteristics_ch1_2"] == "product: CD22"

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["geo_accession"] == "GSM0001"
    assert rows[1]["geo_accession"] == "GSM0002"


def test_archive_extracts_only_gzip_rcc_and_validates_crc(tmp_path: Path) -> None:
    archive = tmp_path / "GSE200296_RAW.tar"
    _write_rcc_tar(archive, ["GSM0001", "GSM0002"])

    files = extract_rcc_archive(archive, tmp_path / "out")

    assert [row["geo_accession"] for row in files] == ["GSM0001", "GSM0002"]
    assert all(row["uncompressed_bytes"] > 0 for row in files)
    assert all((tmp_path / "out" / row["path"]).is_file() for row in files)


def test_crs_annotations_are_preserved_without_binary_label_inference() -> None:
    records = [
        {
            "geo_accession": "GSM0001",
            "!Sample_characteristics_ch1": "CRS grade: 2",
            "!Sample_characteristics_ch1_2": "product: CD22",
        },
        {
            "geo_accession": "GSM0002",
            "!Sample_characteristics_ch1": "CRS grade: 0",
            "!Sample_characteristics_ch1_2": "product: CD22",
        },
    ]

    annotations = extract_raw_crs_annotations(records)

    assert annotations == {
        "GSM0001": ["CRS grade: 2"],
        "GSM0002": ["CRS grade: 0"],
    }


def test_archive_rejects_path_traversal(tmp_path: Path) -> None:
    archive = tmp_path / "unsafe.tar"
    payload = gzip.compress(b"SampleID\tGSM0001\n")
    with tarfile.open(archive, "w") as handle:
        info = tarfile.TarInfo("../GSM0001_sample.RCC.gz")
        info.size = len(payload)
        handle.addfile(info, io.BytesIO(payload))

    try:
        extract_rcc_archive(archive, tmp_path / "out")
    except ValueError as exc:
        assert "Unsafe archive member path" in str(exc)
    else:
        raise AssertionError("Unsafe member path was not rejected.")

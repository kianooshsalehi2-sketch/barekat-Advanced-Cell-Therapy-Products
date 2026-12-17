from __future__ import annotations

import csv
import gzip
import io
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from download_geo200296 import (  # noqa: E402
    build_counts_matrix,
    extract_raw_crs_annotations,
    extract_rcc_archive,
    parse_rcc_counts,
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


def _rcc_text(sample_id: str, counts: list[tuple[str, str, str, int]]) -> str:
    lines = [
        "FileVersion,1.0",
        f"ID,{sample_id}",
        "GeneRLF,CD22_RLF_v1",
        "<Code_Summary>",
        "CodeClass,Name,Accession,Count",
    ]
    lines.extend(
        f"{code_class},{name},{accession},{count}"
        for code_class, name, accession, count in counts
    )
    lines.append("</Code_Summary>")
    return "\n".join(lines) + "\n"


def _write_rcc_tar(path: Path, accessions: list[str]) -> None:
    with tarfile.open(path, "w") as archive:
        for index, accession in enumerate(accessions, start=1):
            payload = gzip.compress(
                _rcc_text(
                    f"RUN-SAMPLE-{index}",
                    [("Endogenous", "CD19", "NM_001", index)],
                ).encode("utf-8")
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


def test_rcc_counts_are_parsed_as_raw_integer_counts(tmp_path: Path) -> None:
    source = tmp_path / "GSM0001_sample.RCC.gz"
    payload = _rcc_text(
        "RUN-SAMPLE-1",
        [
            ("Endogenous", "CD19", "NM_001", 17),
            ("Endogenous", "MS4A1", "NM_002", 0),
        ],
    )
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write(payload)

    parsed = parse_rcc_counts(source, geo_accession="GSM0001")

    assert parsed["geo_accession"] == "GSM0001"
    assert parsed["sample_id"] == "RUN-SAMPLE-1"
    assert parsed["attributes"]["GeneRLF"] == "CD22_RLF_v1"
    assert parsed["features"] == [
        ("Endogenous", "CD19", "NM_001", 17),
        ("Endogenous", "MS4A1", "NM_002", 0),
    ]


def test_counts_matrix_is_written_with_sample_accessions_and_no_normalization(
    tmp_path: Path,
) -> None:
    features = [
        ("Endogenous", "CD19", "NM_001", 17),
        ("Endogenous", "MS4A1", "NM_002", 4),
    ]
    records = [
        {"geo_accession": "GSM0001", "features": features},
        {
            "geo_accession": "GSM0002",
            "features": [
                ("Endogenous", "CD19", "NM_001", 27),
                ("Endogenous", "MS4A1", "NM_002", 9),
            ],
        },
    ]
    output = tmp_path / "counts.csv.gz"

    report = build_counts_matrix(records, output)

    assert report["sample_count"] == 2
    assert report["feature_count"] == 2
    assert report["normalization"] == "NOT_PERFORMED"
    with gzip.open(output, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["CodeClass", "Name", "Accession", "GSM0001", "GSM0002"]
    assert rows[1] == ["Endogenous", "CD19", "NM_001", "17", "27"]




def test_rcc_parser_preserves_control_probe_with_empty_accession(tmp_path: Path) -> None:
    source = tmp_path / "controls.RCC.gz"
    payload = _rcc_text(
        "RUN-SAMPLE-CONTROL",
        [
            ("Positive", "POS_A", "", 4),
            ("Negative", "NEG_A", "", 0),
        ],
    )
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write(payload)

    parsed = parse_rcc_counts(source, geo_accession="GSM0003")

    assert parsed["features"] == [
        ("Positive", "POS_A", "", 4),
        ("Negative", "NEG_A", "", 0),
    ]


def test_counts_matrix_rejects_mismatched_probe_panels(tmp_path: Path) -> None:
    records = [
        {
            "geo_accession": "GSM0001",
            "features": [("Endogenous", "CD19", "NM_001", 17)],
        },
        {
            "geo_accession": "GSM0002",
            "features": [("Endogenous", "MS4A1", "NM_002", 9)],
        },
    ]

    with pytest.raises(ValueError, match="probe panel mismatch"):
        build_counts_matrix(records, tmp_path / "counts.csv.gz")


@pytest.mark.parametrize("bad_count", ["1.5", "-1", "not-a-count"])
def test_rcc_parser_rejects_non_integer_or_negative_counts(
    tmp_path: Path,
    bad_count: str,
) -> None:
    source = tmp_path / "invalid.RCC.gz"
    payload = (
        "ID,RUN-SAMPLE-1\n"
        "<Code_Summary>\n"
        "CodeClass,Name,Accession,Count\n"
        f"Endogenous,CD19,NM_001,{bad_count}\n"
        "</Code_Summary>\n"
    )
    with gzip.open(source, "wt", encoding="utf-8", newline="") as handle:
        handle.write(payload)

    with pytest.raises(ValueError, match="count"):
        parse_rcc_counts(source, "GSM0001")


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

    with pytest.raises(ValueError, match="Unsafe archive member path"):
        extract_rcc_archive(archive, tmp_path / "out")

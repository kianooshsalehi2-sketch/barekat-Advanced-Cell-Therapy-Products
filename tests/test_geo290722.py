from __future__ import annotations

import csv
import gzip

import pytest

from scripts.download_geo290722 import (
    download_baseline_cell_crosswalk,
    parse_author_metadata,
    sample_supplement_url,
)


def _write_metadata(path, rows):
    header = [
        "Cell.id", "Compartment", "Major_Alias", "Alias",
        "Response", "TimePoint_Final", "Axicel",
    ]
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=" ", quotechar='"', lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _write_sample_manifest(path):
    rows = [
        {
            "geo_accession": "GSM8820104",
            "sample_title": "PBMCs, RNA, Leukapheresis, P1",
            "participant_alias": "P1",
            "modality": "RNA",
            "timepoint": "baseline",
        },
        {
            "geo_accession": "GSM8820106",
            "sample_title": "PBMCs, RNA, 4wk post-CAR T, P1",
            "participant_alias": "P1",
            "modality": "RNA",
            "timepoint": "week_4",
        },
        {
            "geo_accession": "GSM8820108",
            "sample_title": "PBMCs, RNA, Leukapheresis, P2",
            "participant_alias": "P2",
            "modality": "RNA",
            "timepoint": "baseline",
        },
        {
            "geo_accession": "GSM8820109",
            "sample_title": "PBMCs, TCR, Leukapheresis, P2",
            "participant_alias": "P2",
            "modality": "TCR",
            "timepoint": "baseline",
        },
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _write_rna_header(path, cells):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerow([*cells, "Gene"])


def test_baseline_crosswalk_maps_exact_cells_through_sample_file_names(tmp_path, monkeypatch):
    manifest = tmp_path / "GSE290722_sample_manifest.csv"
    _write_sample_manifest(manifest)

    def fake_acquire(url, destination, max_bytes, force):
        if "GSM8820104_P1_Leukapheresis" in destination.name:
            cells = ["CELL_A", "CELL_B"]
        elif "GSM8820108_P2_Leukapheresis" in destination.name:
            cells = ["CELL_C", "CELL_D"]
        else:
            raise AssertionError(f"Unexpected sample download: {destination.name}")
        _write_rna_header(destination, cells)
        from scripts.download_geo290722 import sha256_file
        return {
            "bytes": destination.stat().st_size,
            "sha256": sha256_file(destination),
            "downloaded": True,
        }

    monkeypatch.setattr("scripts.download_geo290722.acquire_public_file", fake_acquire)
    report = download_baseline_cell_crosswalk(manifest, tmp_path / "raw")
    assert report["baseline_sample_count"] == 2
    assert report["unique_baseline_participant_aliases"] == 2
    assert report["cell_to_sample"]["CELL_A"]["participant_alias"] == "P1"
    assert report["cell_to_sample"]["CELL_C"]["participant_alias"] == "P2"
    assert "CELL_B" in report["baseline_cell_ids"]
    assert report["retained_file_count"] == 2
    assert report["retained_bytes"] > 0
    assert report["retained_directory"] == "raw"
    assert all(
        (tmp_path / "raw" / item["filename"]).is_file()
        for item in report["source_files"]
    )
    assert all(
        item["artifact_path"].startswith("raw/")
        for item in report["source_files"]
    )


def test_author_metadata_joins_baseline_cells_only_and_preserves_relapsed(tmp_path):
    source = tmp_path / "GSE290722_metadata.csv.gz"
    output = tmp_path / "patient_manifest.csv"
    _write_metadata(
        source,
        [
            ["CELL_A", "T", "CD8 T cells", "Cytotoxic", "LtR", "Leukapheresis", "2"],
            ["CELL_B", "T", "CD8 T cells", "Cytotoxic", "LtR", "Leukapheresis", "3"],
            ["CELL_C", "Myeloid", "Monocytes", "Mono", "R", "Leukapheresis", "0"],
            ["CELL_D", "Myeloid", "Monocytes", "Mono", "R", "Leukapheresis", "0"],
            ["POST_ONLY", "T", "CD8 T cells", "Cytotoxic", "NR", "4wk post-CAR T", "1"],
        ],
    )
    crosswalk = {
        "CELL_A": {"participant_alias": "P1", "geo_accession": "GSM8820104"},
        "CELL_B": {"participant_alias": "P1", "geo_accession": "GSM8820104"},
        "CELL_C": {"participant_alias": "P2", "geo_accession": "GSM8820108"},
        "CELL_D": {"participant_alias": "P2", "geo_accession": "GSM8820108"},
    }
    report = parse_author_metadata(
        source, output, crosswalk, {"CELL_A", "CELL_B", "CELL_C", "CELL_D"}
    )
    assert report["baseline_cell_crosswalk_rows"] == 4
    assert report["nonbaseline_rows_not_used_for_baseline"] == 1
    assert report["unique_baseline_participants_mapped"] == 2
    assert report["patient_response_counts"] == {"LtR": 1, "R": 1}
    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    relapsed = next(row for row in rows if row["participant_id"] == "P2")
    assert relapsed["response_label"] == "Relapsed"
    assert relapsed["baseline_cell_count"] == "2"


def test_duplicate_cell_ids_are_rejected(tmp_path):
    source = tmp_path / "duplicate.csv.gz"
    _write_metadata(
        source,
        [
            ["CELL_A", "T", "CD8", "Cytotoxic", "LtR", "Leukapheresis", "0"],
            ["CELL_A", "T", "CD8", "Cytotoxic", "LtR", "Leukapheresis", "0"],
        ],
    )
    with pytest.raises(ValueError, match="Duplicate GSE290722 Cell.id"):
        parse_author_metadata(source, tmp_path / "out.csv", {}, set())


def test_conflicting_baseline_response_codes_are_not_silently_merged(tmp_path):
    source = tmp_path / "mixed.csv.gz"
    _write_metadata(
        source,
        [
            ["CELL_A", "T", "CD8", "Cytotoxic", "LtR", "Leukapheresis", "0"],
            ["CELL_B", "T", "CD8", "Cytotoxic", "NR", "Leukapheresis", "0"],
        ],
    )
    crosswalk = {
        "CELL_A": {"participant_alias": "P1", "geo_accession": "GSM8820104"},
        "CELL_B": {"participant_alias": "P1", "geo_accession": "GSM8820104"},
    }
    report = parse_author_metadata(
        source, tmp_path / "out.csv", crosswalk, {"CELL_A", "CELL_B"}
    )
    assert report["conflicting_response_participants"] == ["P1"]
    assert report["unique_baseline_participants_mapped"] == 0


def test_author_schema_does_not_require_nonexistent_participant_id(tmp_path):
    source = tmp_path / "bad.csv.gz"
    with gzip.open(source, "wt", encoding="utf-8") as handle:
        handle.write("Cell.id Response\nCELL_A LtR\n")
    with pytest.raises(ValueError, match="Missing GSE290722 columns"):
        parse_author_metadata(source, tmp_path / "out.csv", {}, set())


def test_unmapped_baseline_cells_are_not_assigned_a_patient(tmp_path):
    source = tmp_path / "unmapped.csv.gz"
    _write_metadata(
        source,
        [["UNKNOWN_CELL", "T", "CD8", "Cytotoxic", "R", "Leukapheresis", "0"]],
    )
    report = parse_author_metadata(source, tmp_path / "out.csv", {}, set())
    assert report["baseline_cell_crosswalk_rows"] == 0
    assert report["unmatched_baseline_metadata_rows"] == 1
    assert report["unique_baseline_participants_mapped"] == 0
    assert report["patient_response_counts"] == {}



def test_sample_supplement_url_uses_gsm_level_directory():
    assert sample_supplement_url(
        "GSM8820162",
        "GSM8820162_P13_Leukapheresis_rna.csv.gz",
    ) == (
        "https://ftp.ncbi.nlm.nih.gov/geo/samples/GSM8820nnn/"
        "GSM8820162/suppl/GSM8820162_P13_Leukapheresis_rna.csv.gz"
    )


@pytest.mark.parametrize(
    ("accession", "filename"),
    [
        ("GSE290722", "GSE290722_metadata.csv.gz"),
        ("GSM8820162", "../GSM8820162_other.csv.gz"),
        ("GSM8820162", "GSM8820174_P16_Leukapheresis_rna.csv.gz"),
    ],
)
def test_sample_supplement_url_rejects_mismatched_accession_or_filename(
    accession, filename
):
    with pytest.raises(ValueError):
        sample_supplement_url(accession, filename)


def test_retained_baseline_rna_files_are_hash_pinned(tmp_path, monkeypatch):
    manifest = tmp_path / "GSE290722_sample_manifest.csv"
    _write_sample_manifest(manifest)

    def fake_acquire(url, destination, max_bytes, force):
        cells = (
            ["CELL_A", "CELL_B"]
            if "GSM8820104_P1_Leukapheresis" in destination.name
            else ["CELL_C", "CELL_D"]
        )
        _write_rna_header(destination, cells)
        from scripts.download_geo290722 import sha256_file

        return {
            "bytes": destination.stat().st_size,
            "sha256": sha256_file(destination),
            "downloaded": True,
        }

    monkeypatch.setattr("scripts.download_geo290722.acquire_public_file", fake_acquire)
    report = download_baseline_cell_crosswalk(manifest, tmp_path / "baseline_rna")
    for item in report["source_files"]:
        path = tmp_path / item["artifact_path"]
        assert path.is_file()
        from scripts.download_geo290722 import sha256_file

        assert sha256_file(path) == item["sha256"]
        assert path.stat().st_size == item["bytes"]

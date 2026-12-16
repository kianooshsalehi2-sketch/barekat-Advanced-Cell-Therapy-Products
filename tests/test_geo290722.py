from __future__ import annotations

import csv
import gzip

import pytest

from scripts.download_geo290722 import parse_author_metadata


def _write_metadata(path, rows):
    header = [
        "Cell.id",
        "participant_id",
        "Response",
        "TimePoint_Final",
        "Major_Alias",
    ]
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        writer = csv.writer(
            handle, delimiter=" ", quotechar='"', lineterminator="\n"
        )
        writer.writerow(header)
        writer.writerows(rows)


def test_cells_aggregate_to_patients_and_r_means_relapsed(tmp_path):
    source = tmp_path / "GSE290722_metadata.csv.gz"
    output = tmp_path / "patient_manifest.csv"
    _write_metadata(
        source,
        [
            ["C1", "P1", "LtR", "Leukapheresis", "CD8 T cells"],
            ["C2", "P1", "LtR", "4wk post-CAR T", "CD8 T cells"],
            ["C3", "P2", "R", "Leukapheresis", "Monocytes"],
            ["C4", "P2", "R", "4wk post-CAR T", "Monocytes"],
            ["C5", "P3", "NR", "Leukapheresis", "CD4 T cells"],
        ],
    )

    report = parse_author_metadata(source, output)

    assert report["unique_participants"] == 3
    assert report["patient_response_counts"] == {"LtR": 1, "NR": 1, "R": 1}
    assert report["critical_semantics"] == "R=Relapsed; never interpret R as Responder"
    with output.open(encoding="utf-8", newline="") as handle:
        manifest = list(csv.DictReader(handle))
    relapsed = next(row for row in manifest if row["participant_id"] == "P2")
    assert relapsed["response_label"] == "Relapsed"
    assert relapsed["baseline_cell_count"] == "1"
    assert len(manifest) == 3


def test_conflicting_patient_response_labels_are_rejected(tmp_path):
    source = tmp_path / "mixed.csv.gz"
    _write_metadata(
        source,
        [
            ["C1", "P1", "LtR", "Leukapheresis", "CD8"],
            ["C2", "P1", "NR", "4wk", "CD8"],
        ],
    )

    with pytest.raises(ValueError, match="Multiple author response labels"):
        parse_author_metadata(source, tmp_path / "patient_manifest.csv")


def test_duplicate_cell_ids_are_rejected(tmp_path):
    source = tmp_path / "duplicate.csv.gz"
    _write_metadata(
        source,
        [
            ["C1", "P1", "LtR", "Leukapheresis", "CD8"],
            ["C1", "P2", "R", "Leukapheresis", "CD4"],
        ],
    )

    with pytest.raises(ValueError, match="Duplicate GSE290722 Cell.id"):
        parse_author_metadata(source, tmp_path / "patient_manifest.csv")


def test_missing_required_author_columns_are_rejected(tmp_path):
    source = tmp_path / "bad.csv.gz"
    with gzip.open(source, "wt", encoding="utf-8") as handle:
        handle.write("Cell.id participant_id Response\n")
        handle.write("C1 P1 LtR\n")

    with pytest.raises(ValueError, match="Missing GSE290722 columns"):
        parse_author_metadata(source, tmp_path / "patient_manifest.csv")

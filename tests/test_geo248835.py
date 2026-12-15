from __future__ import annotations

import gzip
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import pytest

from scripts.download_geo248835 import (
    audit_normalized_matrix,
    parse_series_matrix,
)


def write_series_matrix(path, sample_ids, titles, characteristic_rows):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write("!Sample_geo_accession\t" + "\t".join(f'"{x}"' for x in sample_ids) + "\n")
        handle.write("!Sample_title\t" + "\t".join(f'"{x}"' for x in titles) + "\n")
        for key, values in characteristic_rows:
            handle.write(
                "!Sample_characteristics_ch1\t"
                + "\t".join(f'"{key}: {value}"' for value in values)
                + "\n"
            )


def test_parse_series_matrix_preserves_sample_level_arm_and_endpoint_fields(tmp_path):
    path = tmp_path / "series_matrix.txt.gz"
    write_series_matrix(
        path,
        ["GSM1", "GSM2"],
        ["sample-A", "sample-B"],
        [
            ("visit", ["Screening", "Screening"]),
            ("treatment arm", ["Axicabtagene Ciloleucel", "Standard of Care Chemotherapy"]),
            ("event.free.survival.months", ["12.5", "8.0"]),
            ("event.free.survival.event", ["1", "0"]),
            ("grade3_crs", ["Y", "N"]),
            ("grade3_ne", ["N", "Y"]),
            ("ongoing.response", ["Relapsed", "Ongoing Response"]),
        ],
    )
    records = parse_series_matrix(path)
    assert len(records) == 2
    assert records[0]["gsm_accession"] == "GSM1"
    assert records[0]["sample_title"] == "sample-A"
    assert records[0]["treatment arm"] == "Axicabtagene Ciloleucel"
    assert records[0]["event.free.survival.event"] == "1"
    assert records[1]["grade3_ne"] == "Y"


def test_parse_series_matrix_rejects_misaligned_characteristic_rows(tmp_path):
    path = tmp_path / "bad_series_matrix.txt.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as handle:
        handle.write('!Sample_geo_accession\t"GSM1"\t"GSM2"\n')
        handle.write('!Sample_title\t"sample-A"\t"sample-B"\n')
        handle.write('!Sample_characteristics_ch1\t"visit: Screening"\n')
        for field, values in [
            ("treatment arm", ["Axicabtagene Ciloleucel", "Standard of Care Chemotherapy"]),
            ("event.free.survival.months", ["12.5", "8.0"]),
            ("event.free.survival.event", ["1", "0"]),
            ("grade3_crs", ["Y", "N"]),
            ("grade3_ne", ["N", "Y"]),
            ("ongoing.response", ["Relapsed", "Ongoing Response"]),
        ]:
            handle.write(
                "!Sample_characteristics_ch1\t"
                + "\t".join(f'"{field}: {value}"' for value in values)
                + "\n"
            )
    with pytest.raises(ValueError, match="one value per GSM sample"):
        parse_series_matrix(path)


def test_normalized_matrix_audit_requires_exact_column_order(tmp_path):
    path = tmp_path / "normalized.csv.gz"
    frame = pd.DataFrame(
        {"sample-A": [1.0, 2.0], "sample-B": [3.0, 4.0]},
        index=["GENE1", "GENE2"],
    )
    frame.to_csv(path, compression="gzip")
    report = audit_normalized_matrix(path, ["sample-A", "sample-B"], expected_feature_count=None, expected_sample_count=None)
    assert report["feature_count"] == 2
    assert report["sample_count"] == 2
    assert report["series_matrix_sample_order_exact"] is True


def test_normalized_matrix_audit_rejects_reordered_sample_columns(tmp_path):
    path = tmp_path / "reordered.csv.gz"
    frame = pd.DataFrame(
        {"sample-B": [1.0, 2.0], "sample-A": [3.0, 4.0]},
        index=["GENE1", "GENE2"],
    )
    frame.to_csv(path, compression="gzip")
    with pytest.raises(ValueError, match="not in the GEO Series Matrix sample order"):
        audit_normalized_matrix(
            path, ["sample-A", "sample-B"], expected_feature_count=None, expected_sample_count=None
        )

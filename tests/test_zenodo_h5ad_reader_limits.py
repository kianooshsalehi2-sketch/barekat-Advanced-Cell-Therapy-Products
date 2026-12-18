"""Resource-bound regression tests for the H5AD metadata range reader."""

from __future__ import annotations


def _memory_h5ad(monkeypatch, columns, matrix_rows=4):
    import io

    import h5py
    import numpy as np
    from scripts import zenodo_h5ad_obs_reader as reader_module

    buffer = io.BytesIO()
    with h5py.File(buffer, "w") as atlas:
        obs = atlas.create_group("obs")
        for name, values in columns.items():
            obs.create_dataset(
                name,
                data=np.asarray(values, dtype="S"),
            )
        # The reader must not access the expression matrix.
        atlas.create_dataset("X", data=np.zeros((matrix_rows, 3), dtype="float32"))
    payload = buffer.getvalue()

    class MemoryRangeFile(io.BytesIO):
        def __init__(self, url: str, size_bytes: int):
            super().__init__(payload)
            self.bytes_transferred = len(payload)
            self.range_request_count = 1
            self.max_transferred_bytes = reader_module.DEFAULT_RANGE_BUDGET

    monkeypatch.setattr(reader_module, "HttpRangeFile", MemoryRangeFile)
    return reader_module, payload


def test_obs_metadata_extraction_reads_in_bounded_chunks_and_hides_source_patient_ids(
    monkeypatch,
):
    import pytest

    pytest.importorskip("h5py")
    reader_module, payload = _memory_h5ad(
        monkeypatch,
        {
            "Norm_Patient_Name": [
                "source-patient-001",
                "source-patient-001",
                "source-patient-002",
                "source-patient-002",
            ],
            "Product": ["axi-cel", "axi-cel", "tisa-cel", "tisa-cel"],
            "Response": ["CR", "CR", "PR", "PD"],
            "Study": ["study-a", "study-a", "study-b", "study-b"],
        },
    )
    monkeypatch.setattr(reader_module, "METADATA_CHUNK_ROWS", 2)

    result = reader_module.read_patient_obs_metadata(
        {
            "key": "patient-metadata.h5ad",
            "size": len(payload) + 10_000,
            "links": {"self": "https://example.invalid/patient-metadata.h5ad"},
        }
    )

    assert result["status"] == "success"
    assert result["cell_metadata_row_count"] == 4
    assert result["unique_patient_count"] == 2
    assert result["expression_matrix_read"] is False
    assert result["full_h5ad_downloaded"] is False
    assert "2048 rows per read" in result["range_read_policy"]
    assert result["patient_field_conflict_counts"]["Response"] == 1
    assert result["nonmissing_patient_count_by_field"]["Product"] == 2
    serialized = str(result)
    assert "source-patient-001" not in serialized
    assert "source-patient-002" not in serialized
    assert result["table"]["rows"][0]["patient_id"] == "SCREEN_ROW_00000001"


def test_cell_level_counts_are_chunked_and_category_cardinality_is_bounded(monkeypatch):
    import pytest

    pytest.importorskip("h5py")
    reader_module, payload = _memory_h5ad(
        monkeypatch,
        {
            "Product": ["axi-cel", "axi-cel", "tisa-cel", "tisa-cel", "liso-cel"],
            "timepoint": ["baseline", "baseline", "post", "post", "baseline"],
            "orig_ident": ["study-a", "study-a", "study-b", "study-b", "study-c"],
        },
        matrix_rows=5,
    )
    monkeypatch.setattr(reader_module, "METADATA_CHUNK_ROWS", 2)

    result = reader_module.read_patient_obs_metadata(
        {
            "key": "cell-metadata.h5ad",
            "size": len(payload) + 100,
            "links": {"self": "https://example.invalid/cell-metadata.h5ad"},
        }
    )

    assert result["status"] == "patient_identifier_field_missing"
    assert result["patient_level_rows_available"] is False
    assert result["cell_metadata_row_count"] == 5
    assert result["cell_level_category_counts"]["Product"] == [
        {"value": "axi-cel", "count": 2},
        {"value": "tisa-cel", "count": 2},
        {"value": "liso-cel", "count": 1},
    ]


def test_patient_identifier_is_retained_when_metadata_column_budget_is_full():
    from scripts.zenodo_h5ad_obs_reader import (
        MAX_METADATA_COLUMNS,
        select_patient_metadata_fields,
    )

    fields = [f"Response_{index}" for index in range(MAX_METADATA_COLUMNS + 15)]
    fields.append("Norm_Patient_Name")

    selected = select_patient_metadata_fields(fields, "Norm_Patient_Name")
    assert len(selected) == MAX_METADATA_COLUMNS
    assert selected[0] == "Norm_Patient_Name"
    assert "Response_0" in selected
    assert "Response_40" not in selected


def test_h5ad_obs_row_limit_rejects_oversized_columns_before_value_reads():
    import pytest

    from scripts.zenodo_h5ad_obs_reader import (
        MAX_OBS_ROWS,
        _validate_obs_row_count,
    )

    _validate_obs_row_count(MAX_OBS_ROWS, "patient_id")
    with pytest.raises(RuntimeError, match="bounded row budget"):
        _validate_obs_row_count(MAX_OBS_ROWS + 1, "patient_id")


def test_h5ad_obs_chunk_reader_rejects_oversized_single_slice():
    import pytest

    from scripts.zenodo_h5ad_obs_reader import (
        METADATA_CHUNK_ROWS,
        _read_obs_column,
    )

    class FakeH5Py:
        class Group:
            pass

        class Dataset:
            pass

    class FakeDataset(FakeH5Py.Dataset):
        shape = (METADATA_CHUNK_ROWS + 1,)

    class FakeObs:
        def __getitem__(self, field):
            return FakeDataset()

    with pytest.raises(RuntimeError, match="chunk limit"):
        _read_obs_column(
            FakeObs(),
            "patient_id",
            FakeH5Py,
            0,
            METADATA_CHUNK_ROWS + 1,
        )

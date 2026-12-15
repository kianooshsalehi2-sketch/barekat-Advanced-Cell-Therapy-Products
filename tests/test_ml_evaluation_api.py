"""Path-safety tests for the model-evaluation endpoint."""

from pathlib import Path

import pytest
from fastapi import HTTPException

from barekat_cell_therapy.api.routes import ml


def test_evaluation_dataset_defaults_to_synthetic_csv(tmp_path: Path, monkeypatch) -> None:
    dataset_root = tmp_path / "data" / "raw"
    dataset_root.mkdir(parents=True)
    expected = dataset_root / "synthetic_patients.csv"
    expected.write_text("Treatment_Response\n1\n0\n", encoding="utf-8")
    monkeypatch.setattr(ml, "DATASET_ROOT", dataset_root)

    assert ml._resolve_evaluation_dataset(None) == expected.resolve()


def test_evaluation_dataset_rejects_path_traversal(tmp_path: Path, monkeypatch) -> None:
    dataset_root = tmp_path / "data" / "raw"
    dataset_root.mkdir(parents=True)
    outside = tmp_path / "private.csv"
    outside.write_text("secret\nvalue\n", encoding="utf-8")
    monkeypatch.setattr(ml, "DATASET_ROOT", dataset_root)

    with pytest.raises(HTTPException) as exc:
        ml._resolve_evaluation_dataset("../../private.csv")

    assert exc.value.status_code == 400


def test_evaluation_dataset_rejects_symlink_escape(tmp_path: Path, monkeypatch) -> None:
    dataset_root = tmp_path / "data" / "raw"
    dataset_root.mkdir(parents=True)
    outside = tmp_path / "private.csv"
    outside.write_text("secret\nvalue\n", encoding="utf-8")
    link = dataset_root / "linked.csv"
    link.symlink_to(outside)
    monkeypatch.setattr(ml, "DATASET_ROOT", dataset_root)

    with pytest.raises(HTTPException) as exc:
        ml._resolve_evaluation_dataset("linked.csv")

    assert exc.value.status_code == 400


def test_evaluation_dataset_rejects_non_csv_files(tmp_path: Path, monkeypatch) -> None:
    dataset_root = tmp_path / "data" / "raw"
    dataset_root.mkdir(parents=True)
    non_csv = dataset_root / "dataset.json"
    non_csv.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ml, "DATASET_ROOT", dataset_root)

    with pytest.raises(HTTPException) as exc:
        ml._resolve_evaluation_dataset("dataset.json")

    assert exc.value.status_code == 400


def test_evaluation_dataset_returns_404_for_missing_file(tmp_path: Path, monkeypatch) -> None:
    dataset_root = tmp_path / "data" / "raw"
    dataset_root.mkdir(parents=True)
    monkeypatch.setattr(ml, "DATASET_ROOT", dataset_root)

    with pytest.raises(HTTPException) as exc:
        ml._resolve_evaluation_dataset("missing.csv")

    assert exc.value.status_code == 404

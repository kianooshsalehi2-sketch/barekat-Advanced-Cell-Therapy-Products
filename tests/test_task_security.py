"""Adversarial checks for untrusted Celery task arguments."""

import pytest

from barekat_cell_therapy.tasks import (
    generate_synthetic_data_task,
    train_model_task,
)


def test_training_task_rejects_absolute_path_outside_raw(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    outside = tmp_path / "private.csv"
    outside.write_text("secret\nvalue\n", encoding="utf-8")
    with pytest.raises(ValueError, match="inside data/raw"):
        train_model_task.run(str(outside))


def test_training_task_rejects_relative_path_traversal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="inside data/raw"):
        train_model_task.run("../../private.csv")


def test_training_task_enforces_file_size_and_row_limits(tmp_path, monkeypatch):
    from barekat_cell_therapy.tasks import MAX_TRAINING_DATASET_BYTES, MAX_TRAINING_DATASET_ROWS
    from barekat_cell_therapy import tasks

    monkeypatch.chdir(tmp_path)
    raw = tmp_path / "data" / "raw"
    raw.mkdir(parents=True)
    file_path = raw / "dataset.csv"
    file_path.write_text("value\n123456789\n", encoding="utf-8")
    monkeypatch.setattr(tasks, "MAX_TRAINING_DATASET_BYTES", 5)
    with pytest.raises(ValueError, match="maximum permitted size"):
        train_model_task.run("dataset.csv")

    monkeypatch.setattr(tasks, "MAX_TRAINING_DATASET_BYTES", 1024)
    monkeypatch.setattr(tasks, "MAX_TRAINING_DATASET_ROWS", 1)
    file_path.write_text("value\n1\n2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="maximum permitted row count"):
        train_model_task.run("dataset.csv")


@pytest.mark.parametrize("value", [0, -1, 100_001, True, "100"])
def test_synthetic_generation_task_bounds_patient_count(value):
    with pytest.raises(ValueError, match="n_patients"):
        generate_synthetic_data_task.run(value)

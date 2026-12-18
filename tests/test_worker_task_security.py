"""Security regression tests for Celery worker input boundaries."""

import json
from types import SimpleNamespace
import uuid

import pytest

from barekat_cell_therapy import tasks


def test_worker_training_csv_path_rejects_traversal_and_external_symlinks(monkeypatch, tmp_path):
    data_root = tmp_path / "shared-data"
    raw_root = data_root / "raw"
    raw_root.mkdir(parents=True)
    outside = tmp_path / "outside.csv"
    outside.write_text("patient_id,value\nP1,1\n", encoding="utf-8")
    (raw_root / "linked.csv").symlink_to(outside)
    monkeypatch.setattr(
        tasks,
        "get_settings",
        lambda: SimpleNamespace(data_root=str(data_root)),
    )

    with pytest.raises(ValueError, match="inside the configured data_root"):
        tasks._training_csv_path("../outside.csv")
    with pytest.raises(ValueError, match="inside the configured data_root"):
        tasks._training_csv_path("linked.csv")


def test_worker_training_csv_path_accepts_only_existing_csv_under_data_root(monkeypatch, tmp_path):
    data_root = tmp_path / "shared-data"
    raw_root = data_root / "raw"
    raw_root.mkdir(parents=True)
    source = raw_root / "cohort.csv"
    source.write_text("patient_id,value\nP1,1\n", encoding="utf-8")
    monkeypatch.setattr(
        tasks,
        "get_settings",
        lambda: SimpleNamespace(data_root=str(data_root)),
    )

    assert tasks._training_csv_path("cohort.csv") == source.resolve()
    assert tasks._training_csv_path("data/raw/cohort.csv") == source.resolve()


def test_synthetic_generation_task_rejects_unbounded_population(monkeypatch):
    monkeypatch.setattr(
        tasks,
        "generate_cell_therapy_data",
        lambda **kwargs: pytest.fail("generator must not run for invalid population size"),
    )
    with pytest.raises(ValueError, match="between 1 and 100000"):
        tasks.generate_synthetic_data_task.run(n_patients=100_001)


def test_batch_task_rejects_invalid_payload_before_database_access(monkeypatch):
    monkeypatch.setattr(
        tasks,
        "SessionLocal",
        lambda: pytest.fail("database must not be accessed for invalid task payload"),
    )
    with pytest.raises(ValueError, match="Batch simulation payload is invalid"):
        tasks.batch_simulate_task.run(str(uuid.uuid4()), ["../outside"])


def test_batch_task_requires_a_registered_job(monkeypatch):
    class Query:
        def filter(self, *args, **kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return None

    class FakeDB:
        def query(self, model):
            return Query()

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(tasks, "SessionLocal", FakeDB)
    with pytest.raises(RuntimeError, match="^Batch simulation failed$"):
        tasks.batch_simulate_task.run(str(uuid.uuid4()), ["CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])


def test_batch_task_does_not_persist_raw_exception_text(monkeypatch):
    job = SimpleNamespace(
        job_id=str(uuid.uuid4()),
        job_type="simulate",
        total_items=1,
        status="pending",
        completed_items=0,
        results_json=None,
        completed_at=None,
    )

    class Query:
        def filter(self, *args, **kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return job

    class FakeDB:
        def query(self, model):
            return Query()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(tasks, "SessionLocal", FakeDB)
    monkeypatch.setattr(
        tasks,
        "create_car_design",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("private PHI / secret token must not be persisted")
        ),
    )
    with pytest.raises(RuntimeError, match="^Batch simulation failed$") as exc:
        tasks.batch_simulate_task.run(job.job_id, ["CFP_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])

    assert exc.value.__cause__ is None
    assert job.status == "failed"
    assert json.loads(job.results_json) == {"error": "Batch simulation failed"}
    assert "private PHI" not in job.results_json

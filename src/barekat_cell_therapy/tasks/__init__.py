"""Celery tasks."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from barekat_cell_therapy.core.database import SessionLocal
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.trainer import train_response_model
from barekat_cell_therapy.models.patient import BatchJob
from barekat_cell_therapy.schemas import CarDesignRequest, SimulationRequest
from barekat_cell_therapy.services.therapy import create_car_design, run_simulation
from barekat_cell_therapy.services.audit import write_audit
from barekat_cell_therapy.tasks.celery_app import celery_app


MAX_TRAINING_DATASET_BYTES = 25 * 1024 * 1024
MAX_TRAINING_DATASET_ROWS = 100_000
MAX_SYNTHETIC_PATIENTS_PER_TASK = 100_000


def _resolve_training_dataset(csv_path: str) -> Path:
    """Resolve untrusted task arguments strictly beneath data/raw."""
    if not isinstance(csv_path, str) or not csv_path or len(csv_path) > 1024 or "\x00" in csv_path:
        raise ValueError("Invalid training dataset path")
    data_root = (Path.cwd() / "data" / "raw").resolve()
    requested = Path(csv_path)
    if requested.is_absolute():
        path = requested.resolve()
    elif requested.parts[:2] == ("data", "raw"):
        path = (Path.cwd() / requested).resolve()
    else:
        path = (data_root / requested).resolve()
    try:
        path.relative_to(data_root)
    except ValueError as exc:
        raise ValueError("Training dataset must be inside data/raw") from exc
    if path.suffix.lower() != ".csv":
        raise ValueError("Only CSV training datasets are supported")
    if not path.is_file():
        raise FileNotFoundError("Training dataset not found")
    if path.stat().st_size > MAX_TRAINING_DATASET_BYTES:
        raise ValueError("Training dataset exceeds the maximum permitted size")
    return path


@celery_app.task(name="barekat_cell_therapy.generate_synthetic_data")
def generate_synthetic_data_task(n_patients: int = 300) -> dict:
    if (
        isinstance(n_patients, bool)
        or not isinstance(n_patients, int)
        or not 1 <= n_patients <= MAX_SYNTHETIC_PATIENTS_PER_TASK
    ):
        raise ValueError("n_patients must be between 1 and 100000")
    df = generate_cell_therapy_data(n_patients=n_patients)
    path = Path("data/raw/synthetic_patients.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return {"path": str(path), "n_patients": len(df)}


@celery_app.task(name="barekat_cell_therapy.train_model")
def train_model_task(csv_path: str = "data/raw/synthetic_patients.csv") -> dict:
    import pandas as pd

    path = _resolve_training_dataset(csv_path)
    df = pd.read_csv(path, nrows=MAX_TRAINING_DATASET_ROWS + 1)
    if len(df) > MAX_TRAINING_DATASET_ROWS:
        raise ValueError("Training dataset exceeds the maximum permitted row count")
    return train_response_model(df)


@celery_app.task(name="barekat_cell_therapy.batch_simulate")
def batch_simulate_task(job_id: str, patient_ids: list[str], actor_id: str | None = None) -> dict:
    db = SessionLocal()
    try:
        job = db.query(BatchJob).filter(BatchJob.job_id == job_id).first()
        if job is None:
            raise ValueError("Batch job not found")
        stored_patient_ids = json.loads(job.patient_ids_json or "[]")
        if stored_patient_ids != patient_ids or job.owner_user_id != actor_id:
            raise PermissionError("Batch task scope does not match its authorized job")
        job.status = "running"
        write_audit(
            db,
            "batch_job.started",
            "batch_job",
            job_id,
            actor_id=actor_id,
            detail={"count": len(patient_ids)},
            commit=False,
        )
        db.commit()

        results = []
        from barekat_cell_therapy.services.patient_access import require_patient_access
        from barekat_cell_therapy.models.user import User
        actor = db.query(User).filter(User.user_id == actor_id, User.is_active.is_(True)).first() if actor_id else None
        for pid in patient_ids:
            require_patient_access(db, actor, pid, 'manage')
            design = create_car_design(db, CarDesignRequest(patient_id=pid), actor_id=actor_id)
            sim = run_simulation(
                db,
                SimulationRequest(patient_id=pid, design_id=design.design_id), actor_id=actor_id,
            )
            results.append(sim.model_dump(mode="json"))
            if job:
                job.completed_items = len(results)
                db.commit()

        if job:
            job.status = "completed"
            job.results_json = json.dumps(results)
            job.completed_at = datetime.now(timezone.utc)
            write_audit(
                db,
                "batch_job.completed",
                "batch_job",
                job_id,
                actor_id=actor_id,
                detail={"count": len(results)},
                commit=False,
            )
            db.commit()

        return {"job_id": job_id, "completed": len(results)}
    except Exception as exc:
        if job:
            job.status = "failed"
            job.results_json = json.dumps({
                "error": "Batch processing failed",
                "error_type": type(exc).__name__,
            })
            write_audit(
                db,
                "batch_job.failed",
                "batch_job",
                job_id,
                actor_id=actor_id,
            )
            db.commit()
        raise
    finally:
        db.close()

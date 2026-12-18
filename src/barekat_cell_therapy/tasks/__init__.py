"""Celery tasks with strict payload and filesystem boundaries."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import SessionLocal
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.trainer import train_response_model
from barekat_cell_therapy.models.patient import BatchJob
from barekat_cell_therapy.schemas import (
    BatchSimulateRequest,
    CarDesignRequest,
    SimulationRequest,
)
from barekat_cell_therapy.services.audit import write_audit
from barekat_cell_therapy.services.therapy import create_car_design, run_simulation
from barekat_cell_therapy.tasks.celery_app import celery_app


MAX_SYNTHETIC_PATIENTS = 100_000
MAX_TRAINING_CSV_BYTES = 100 * 1024 * 1024
MAX_TRAINING_ROWS = 100_000


def _training_csv_path(csv_path: str) -> Path:
    """Resolve worker CSV inputs beneath the configured shared data root only."""
    if not isinstance(csv_path, str) or not csv_path or len(csv_path) > 512:
        raise ValueError("Training CSV path is invalid")
    requested = Path(csv_path)
    data_root = Path(get_settings().data_root).resolve()
    raw_root = (data_root / "raw").resolve()
    if requested.is_absolute():
        path = requested.resolve()
    elif requested.parts[:2] == ("data", "raw"):
        path = (raw_root / Path(*requested.parts[2:])).resolve()
    else:
        path = (raw_root / requested).resolve()
    try:
        path.relative_to(raw_root)
    except ValueError:
        raise ValueError("Training CSV must be inside the configured data_root/raw directory") from None
    if path.suffix.lower() != ".csv" or not path.is_file():
        raise ValueError("Training dataset must be an existing CSV file")
    if path.stat().st_size > MAX_TRAINING_CSV_BYTES:
        raise ValueError("Training CSV exceeds the 100 MiB processing limit")
    return path


@celery_app.task(name="barekat_cell_therapy.generate_synthetic_data")
def generate_synthetic_data_task(n_patients: int = 300) -> dict:
    if type(n_patients) is not int or not 1 <= n_patients <= MAX_SYNTHETIC_PATIENTS:
        raise ValueError("n_patients must be an integer between 1 and 100000")
    df = generate_cell_therapy_data(n_patients=n_patients)
    raw_root = (Path(get_settings().data_root).resolve() / "raw").resolve()
    raw_root.mkdir(parents=True, exist_ok=True)
    path = raw_root / "synthetic_patients.csv"
    if path.is_symlink():
        raise ValueError("Synthetic dataset output must not be a symlink")
    df.to_csv(path, index=False)
    return {"path": str(path), "n_patients": len(df)}


@celery_app.task(name="barekat_cell_therapy.train_model")
def train_model_task(csv_path: str = "data/raw/synthetic_patients.csv") -> dict:
    path = _training_csv_path(csv_path)
    try:
        df = pd.read_csv(path, nrows=MAX_TRAINING_ROWS + 1)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError, OSError):
        raise ValueError("Training dataset is not a readable CSV file") from None
    if len(df) > MAX_TRAINING_ROWS:
        raise ValueError("Training CSV exceeds the 100000-row processing limit")
    return train_response_model(df)


@celery_app.task(name="barekat_cell_therapy.batch_simulate")
def batch_simulate_task(
    job_id: str, patient_ids: list[str], actor_id: str | None = None
) -> dict:
    try:
        parsed_job_id = uuid.UUID(job_id)
    except (AttributeError, TypeError, ValueError):
        raise ValueError("Batch job identifier must be a UUID") from None
    if str(parsed_job_id) != job_id.lower():
        raise ValueError("Batch job identifier must use canonical UUID format")
    try:
        validated_ids = BatchSimulateRequest(patient_ids=patient_ids).patient_ids
    except ValidationError:
        raise ValueError("Batch simulation payload is invalid") from None

    db = SessionLocal()
    job = None
    try:
        job = (
            db.query(BatchJob)
            .filter(BatchJob.job_id == str(parsed_job_id))
            .with_for_update()
            .first()
        )
        if job is None:
            raise ValueError("Batch job was not found")
        stored_ids = json.loads(job.patient_ids_json or "[]")
        if (
            stored_ids != validated_ids
            or job.owner_user_id != actor_id
            or job.job_type != "simulate"
            or job.total_items != len(validated_ids)
        ):
            raise PermissionError("Batch task scope does not match its authorized job")
        if job.status != "pending":
            return {
                "job_id": job.job_id,
                "status": job.status,
                "completed": job.completed_items,
            }

        from barekat_cell_therapy.models.user import User
        from barekat_cell_therapy.services.patient_access import require_patient_access

        actor = None
        if actor_id is not None:
            actor = db.query(User).filter(
                User.user_id == actor_id, User.is_active.is_(True)
            ).first()
            if actor is None:
                raise PermissionError("Batch task owner is unavailable")
        elif get_settings().auth_required:
            raise PermissionError("Authenticated batch job owner is required")

        for patient_id in validated_ids:
            require_patient_access(db, actor, patient_id, "manage")

        job.status = "running"
        write_audit(
            db, "batch_job.started", "batch_job", job_id,
            actor_id=actor_id, detail={"count": len(validated_ids)}, commit=False,
        )
        db.commit()

        results = []
        for patient_id in validated_ids:
            require_patient_access(db, actor, patient_id, "manage")
            design = create_car_design(
                db, CarDesignRequest(patient_id=patient_id), actor_id=actor_id
            )
            simulation = run_simulation(
                db,
                SimulationRequest(patient_id=patient_id, design_id=design.design_id),
                actor_id=actor_id,
            )
            results.append(simulation.model_dump(mode="json"))
            job.completed_items = len(results)
            db.commit()

        job.status = "completed"
        job.results_json = json.dumps(results)
        job.completed_at = datetime.now(timezone.utc)
        write_audit(
            db, "batch_job.completed", "batch_job", job_id,
            actor_id=actor_id, detail={"count": len(results)}, commit=False,
        )
        db.commit()
        return {"job_id": job_id, "completed": len(results)}
    except Exception:
        db.rollback()
        if job is not None:
            try:
                job.status = "failed"
                job.results_json = json.dumps({"error": "Batch simulation failed"})
                write_audit(
                    db, "batch_job.failed", "batch_job", job_id,
                    actor_id=actor_id, commit=False,
                )
                db.commit()
            except Exception:
                db.rollback()
        raise RuntimeError("Batch simulation failed") from None
    finally:
        db.close()

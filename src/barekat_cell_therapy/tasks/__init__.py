"""Celery tasks."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from barekat_cell_therapy.core.database import SessionLocal
from barekat_cell_therapy.core.phi import decrypt_value
from barekat_cell_therapy.data.synthetic import generate_cell_therapy_data
from barekat_cell_therapy.ml.trainer import train_response_model
from barekat_cell_therapy.models.patient import BatchJob
from barekat_cell_therapy.models.project import Project
from barekat_cell_therapy.models.workspace import Workspace
from barekat_cell_therapy.schemas import CarDesignRequest, SimulationRequest
from barekat_cell_therapy.services.therapy import create_car_design, run_simulation
from barekat_cell_therapy.tasks.celery_app import celery_app


@celery_app.task(name="barekat_cell_therapy.generate_synthetic_data")
def generate_synthetic_data_task(n_patients: int = 300) -> dict:
    df = generate_cell_therapy_data(n_patients=n_patients)
    path = "data/raw/synthetic_patients.csv"
    df.to_csv(path, index=False)
    return {"path": path, "n_patients": len(df)}


@celery_app.task(name="barekat_cell_therapy.train_model")
def train_model_task(csv_path: str = "data/raw/synthetic_patients.csv") -> dict:
    import pandas as pd

    source_path = Path(csv_path)
    df = pd.read_csv(source_path)
    source_classification = (
        "synthetic_generated"
        if source_path.as_posix() == "data/raw/synthetic_patients.csv"
        else "user_supplied_unverified"
    )
    provenance = {
        "source_classification": source_classification,
        "source_file": source_path.as_posix(),
        "source_file_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "clinical_use": False,
    }
    return train_response_model(df, training_data_provenance=provenance)


@celery_app.task(name="barekat_cell_therapy.batch_simulate")
def batch_simulate_task(
    job_id: str, patient_ids_envelope: str, project_id: str | None = None
) -> dict:
    """Process a batch whose patient identifiers are encrypted in the Celery message."""
    context = f"celery:batch:{job_id}"
    patient_ids = json.loads(decrypt_value(patient_ids_envelope, context))
    if (
        not isinstance(patient_ids, list)
        or not patient_ids
        or any(not isinstance(patient_id, str) or not patient_id for patient_id in patient_ids)
    ):
        raise ValueError("Encrypted batch patient identifier payload is invalid.")
    db = SessionLocal()
    job = None
    try:
        job_query = db.query(BatchJob).filter(BatchJob.job_id == job_id)
        if project_id is not None:
            job_query = job_query.filter(BatchJob.project_id == project_id)
        job = job_query.first()
        if job is None or job.project_id != project_id:
            raise ValueError("Batch job does not belong to the requested project.")

        if project_id is not None:
            project = db.query(Project).filter(Project.project_id == project_id).first()
            workspace = (
                db.query(Workspace)
                .filter(Workspace.workspace_id == project.workspace_id)
                .first()
                if project is not None
                else None
            )
            if (
                project is None
                or workspace is None
                or project.status != "active"
                or workspace.status != "active"
            ):
                raise ValueError("Batch project or workspace is unavailable or archived.")

        job.status = "running"
        db.commit()

        results = []
        for pid in patient_ids:
            design = create_car_design(
                db, CarDesignRequest(project_id=project_id, patient_id=pid), project_id=project_id
            )
            sim = run_simulation(
                db,
                SimulationRequest(project_id=project_id, patient_id=pid, design_id=design.design_id),
                project_id=project_id,
            )
            results.append(sim.model_dump(mode="json"))
            if job:
                job.completed_items = len(results)
                db.commit()

        if job:
            job.status = "completed"
            job.results_json = json.dumps(results)
            job.completed_at = datetime.now(timezone.utc)
            db.commit()

        return {"job_id": job_id, "completed": len(results)}
    except Exception as exc:
        if job:
            job.status = "failed"
            job.results_json = json.dumps({"error": str(exc)})
            db.commit()
        raise
    finally:
        db.close()

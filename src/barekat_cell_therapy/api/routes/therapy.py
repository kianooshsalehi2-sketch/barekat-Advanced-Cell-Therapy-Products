"""Simulation and therapy plan endpoints."""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.phi import blind_index, encrypt_value
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.patient import BatchJob, Patient, Simulation
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.pipeline.simulation import ModelNotApprovedError
from barekat_cell_therapy.schemas import (
    BatchJobResponse,
    BatchSimulateRequest,
    ProtocolRequest,
    ProtocolResponse,
    SimulationRequest,
    SimulationResponse,
    TherapyPlanRequest,
    TherapyPlanResponse,
)
from barekat_cell_therapy.services import therapy
from barekat_cell_therapy.services.project_access import require_project_access
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()


@router.post("/simulations/", response_model=SimulationResponse, status_code=201)
def create_simulation(
    payload: SimulationRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> SimulationResponse:
    project = require_project_access(db, payload.project_id, user, write=True)
    project_id = project.project_id if project else None
    try:
        return therapy.run_simulation(
            db, payload, actor_id=user.user_id if user else None, project_id=project_id
        )
    except ModelNotApprovedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/simulations/{simulation_id}", response_model=SimulationResponse)
def get_simulation(
    simulation_id: str,
    project_id: str | None = None,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> SimulationResponse:
    project = require_project_access(db, project_id, user)
    query = db.query(Simulation).filter(Simulation.simulation_id == simulation_id)
    if project is not None:
        query = query.filter(Simulation.project_id == project.project_id)
    row = query.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Simulation not found")
    write_audit(
        db, "simulation.read", "simulation", simulation_id,
        actor_id=user.user_id if user else None, project_id=row.project_id,
    )
    return therapy.simulation_to_response(row)


@router.post("/protocols/", response_model=ProtocolResponse, status_code=201)
def create_protocol(
    payload: ProtocolRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> ProtocolResponse:
    project = require_project_access(db, payload.project_id, user, write=True)
    project_id = project.project_id if project else None
    try:
        return therapy.create_protocol(
            db, payload, actor_id=user.user_id if user else None, project_id=project_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/therapy/plan", response_model=TherapyPlanResponse, status_code=201)
def create_therapy_plan(
    payload: TherapyPlanRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> TherapyPlanResponse:
    project = require_project_access(db, payload.project_id, user, write=True)
    project_id = project.project_id if project else None
    try:
        return therapy.create_therapy_plan(
            db, payload, actor_id=user.user_id if user else None, project_id=project_id
        )
    except ModelNotApprovedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/simulations/batch", response_model=BatchJobResponse, status_code=202)
def batch_simulate(
    payload: BatchSimulateRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> BatchJobResponse:
    project = require_project_access(db, payload.project_id, user, write=True)
    project_id = project.project_id if project else None
    if project_id is not None:
        requested_hashes = {
            blind_index(patient_id, "patients.patient_id")
            for patient_id in payload.patient_ids
        }
        scoped_hashes = {
            row[0]
            for row in db.query(Patient.patient_id_hash).filter(
                Patient.project_id == project_id,
                Patient.patient_id_hash.in_(requested_hashes),
            ).all()
        }
        if scoped_hashes != requested_hashes:
            raise HTTPException(status_code=404, detail="One or more patients were not found in this project")
    job_id = str(uuid.uuid4())
    patient_ids_envelope = encrypt_value(
        json.dumps(payload.patient_ids, ensure_ascii=False, separators=(",", ":")),
        f"celery:batch:{job_id}",
    )
    job = BatchJob(
        job_id=job_id,
        project_id=project_id,
        job_type="simulate",
        status="pending",
        total_items=len(payload.patient_ids),
        completed_items=0,
    )
    db.add(job)
    db.commit()

    queued = False
    try:
        from barekat_cell_therapy.tasks import batch_simulate_task

        async_result = batch_simulate_task.delay(job_id, patient_ids_envelope, project_id)
        queued = async_result is not None
    except Exception:
        queued = False

    if not queued:
        from barekat_cell_therapy.tasks import batch_simulate_task

        try:
            batch_simulate_task(job_id, patient_ids_envelope, project_id)
        except ModelNotApprovedError:
            # The task persists a failed job with the explicit missing-model reason.
            pass
        db.refresh(job)

    return BatchJobResponse(
        job_id=job_id,
        job_type="simulate",
        status=job.status,
        total_items=len(payload.patient_ids),
        completed_items=job.completed_items,
    )


@router.get("/jobs/{job_id}", response_model=BatchJobResponse)
def get_job(
    job_id: str,
    project_id: str | None = None,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> BatchJobResponse:
    import json

    project = require_project_access(db, project_id, user)
    query = db.query(BatchJob).filter(BatchJob.job_id == job_id)
    if project is not None:
        query = query.filter(BatchJob.project_id == project.project_id)
    job = query.first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    write_audit(
        db, "batch_job.read", "batch_job", job_id,
        actor_id=user.user_id if user else None, project_id=job.project_id,
    )
    results = []
    if job.results_json:
        try:
            results = [SimulationResponse(**r) for r in json.loads(job.results_json)]
        except Exception:
            results = []
    return BatchJobResponse(
        job_id=job.job_id,
        job_type=job.job_type,
        status=job.status,
        total_items=job.total_items,
        completed_items=job.completed_items,
        results=results,
    )

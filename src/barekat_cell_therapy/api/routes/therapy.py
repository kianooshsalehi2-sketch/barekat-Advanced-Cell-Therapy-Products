"""Patient-scoped simulation and therapy-plan endpoints."""
import json
import uuid

import structlog
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.patient import BatchJob, Simulation
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import (
    BatchJobResponse, BatchSimulateRequest, ProtocolRequest, ProtocolResponse,
    SimulationRequest, SimulationResponse, TherapyPlanRequest, TherapyPlanResponse,
)
from barekat_cell_therapy.services import therapy
from barekat_cell_therapy.services.audit import write_audit
from barekat_cell_therapy.services.exceptions import ResourceConflictError
from barekat_cell_therapy.services.patient_access import require_patient_access

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.post("/simulations/", response_model=SimulationResponse, status_code=201)
def create_simulation(
    payload: SimulationRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> SimulationResponse:
    require_patient_access(db, user, payload.patient_id, "manage")
    try:
        return therapy.run_simulation(db, payload, actor_id=user.user_id if user else None)
    except ResourceConflictError as exc:
        raise HTTPException(status_code=409, detail="CAR design does not belong to the requested patient") from exc
    except ValueError:
        raise HTTPException(status_code=404, detail="Referenced research resource is unavailable") from None


@router.get("/simulations/{simulation_id}", response_model=SimulationResponse)
def get_simulation(
    simulation_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> SimulationResponse:
    row = db.query(Simulation).filter(Simulation.simulation_id == simulation_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Simulation not found")
    require_patient_access(db, user, row.patient_id, "read")
    write_audit(
        db, "simulation.read", "simulation", simulation_id,
        actor_id=user.user_id if user else None,
    )
    return therapy.simulation_to_response(row)


@router.post("/protocols/", response_model=ProtocolResponse, status_code=201)
def create_protocol(
    payload: ProtocolRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> ProtocolResponse:
    require_patient_access(db, user, payload.patient_id, "manage")
    try:
        return therapy.create_protocol(db, payload, actor_id=user.user_id if user else None)
    except ResourceConflictError as exc:
        raise HTTPException(status_code=409, detail="CAR design does not belong to the requested patient") from exc
    except ValueError:
        raise HTTPException(status_code=404, detail="Referenced research resource is unavailable") from None


@router.post("/therapy/plan", response_model=TherapyPlanResponse, status_code=201)
def create_therapy_plan(
    payload: TherapyPlanRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> TherapyPlanResponse:
    with therapy.therapy_plan_access_guard(db):
        require_patient_access(db, user, payload.patient_id, "manage")
        try:
            return therapy.create_therapy_plan(
                db, payload, actor_id=user.user_id if user else None
            )
        except ResourceConflictError as exc:
            raise HTTPException(
                status_code=409,
                detail="CAR design does not belong to the requested patient",
            ) from exc
        except ValueError:
            raise HTTPException(
                status_code=404,
                detail="Referenced research resource is unavailable",
            ) from None


@router.post("/simulations/batch", response_model=BatchJobResponse, status_code=202)
def batch_simulate(
    payload: BatchSimulateRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> BatchJobResponse:
    for patient_id in payload.patient_ids:
        require_patient_access(db, user, patient_id, "manage")

    job_id = str(uuid.uuid4())
    job = BatchJob(
        job_id=job_id, job_type="simulate", status="pending",
        total_items=len(payload.patient_ids), completed_items=0,
        owner_user_id=user.user_id if user else None,
        patient_ids_json=json.dumps(payload.patient_ids),
    )
    db.add(job)
    write_audit(
        db, "batch_job.submit", "batch_job", job_id,
        actor_id=user.user_id if user else None,
        detail={"count": len(payload.patient_ids)}, commit=False,
    )
    db.commit()

    from barekat_cell_therapy.tasks import batch_simulate_task
    actor_id = user.user_id if user else None
    try:
        async_result = batch_simulate_task.delay(job_id, payload.patient_ids, actor_id)
        if async_result is None:
            raise RuntimeError("Task queue did not return a job handle")
    except Exception as queue_error:
        logger.warning("batch_queue_unavailable", job_id=job_id, error_type=type(queue_error).__name__)
        try:
            batch_simulate_task(job_id, payload.patient_ids, actor_id)
        except Exception:
            db.refresh(job)
            logger.error("batch_fallback_failed", job_id=job_id)
            raise HTTPException(
                status_code=503,
                detail="Batch simulation could not be scheduled; inspect the job status",
            ) from None
        db.refresh(job)

    return BatchJobResponse(
        job_id=job_id, job_type="simulate", status=job.status,
        total_items=job.total_items, completed_items=job.completed_items,
    )


@router.get("/jobs/{job_id}", response_model=BatchJobResponse)
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> BatchJobResponse:
    job = db.query(BatchJob).filter(BatchJob.job_id == job_id).first()
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if user is not None:
        patient_ids = json.loads(job.patient_ids_json or "[]")
        if not patient_ids:
            raise HTTPException(status_code=404, detail="Job not found")
        for patient_id in patient_ids:
            require_patient_access(db, user, patient_id, "read")

    results = []
    if job.results_json:
        try:
            decoded = json.loads(job.results_json)
        except (json.JSONDecodeError, TypeError):
            logger.error("batch_result_json_invalid", job_id=job_id)
            raise HTTPException(status_code=500, detail="Stored batch result is invalid") from None
        if isinstance(decoded, list):
            try:
                results = [therapy.research_only_simulation_response(item) for item in decoded]
            except (TypeError, ValueError):
                logger.error("batch_result_schema_invalid", job_id=job_id)
                raise HTTPException(status_code=500, detail="Stored batch result is invalid") from None
        elif job.status != "failed":
            raise HTTPException(status_code=500, detail="Stored batch result is invalid")
    write_audit(
        db, "batch_job.read", "batch_job", job.job_id,
        actor_id=user.user_id if user else None,
    )
    return BatchJobResponse(
        job_id=job.job_id, job_type=job.job_type, status=job.status,
        total_items=job.total_items, completed_items=job.completed_items, results=results,
    )

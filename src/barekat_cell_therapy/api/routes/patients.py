"""Patient profile endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.user import User
from pydantic import BaseModel, Field

from barekat_cell_therapy.schemas import PatientCreate, PatientResponse
from barekat_cell_therapy.services import therapy
from barekat_cell_therapy.services.audit import write_audit
from barekat_cell_therapy.services.patient_access import (
    grant_patient_access,
    require_patient_access,
    revoke_patient_access,
)

router = APIRouter()


class PatientAccessGrantRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    permission: str = Field(default="read", pattern="^(read|manage)$")


@router.post("/patients/", response_model=PatientResponse, status_code=201)
def register_patient(
    payload: PatientCreate,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> PatientResponse:
    existing = therapy.get_patient(db, payload.patient_id)
    if existing:
        # Do not let an unassigned clinician enumerate existing patient identifiers.
        require_patient_access(db, user, payload.patient_id)
        raise HTTPException(status_code=409, detail="Patient already exists")
    return therapy.create_patient(db, payload, actor_id=user.user_id if user else None)


@router.get("/patients/{patient_id}", response_model=PatientResponse)
def get_patient(
    patient_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> PatientResponse:
    require_patient_access(db, user, patient_id)
    patient = therapy.get_patient(db, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    # PHI read access is always traceable to an actor
    write_audit(db, "patient.read", "patient", patient_id, actor_id=user.user_id if user else None)
    return therapy.patient_to_response(patient)


@router.post("/patients/{patient_id}/access", status_code=201)
def grant_access(
    patient_id: str,
    payload: PatientAccessGrantRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("admin")),
) -> dict:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    grant = grant_patient_access(
        db, patient_id, payload.user_id, user.user_id, payload.permission
    )
    return {
        "patient_id": grant.patient_id,
        "user_id": grant.user_id,
        "permission": grant.permission,
        "active": grant.revoked_at is None,
    }


@router.delete("/patients/{patient_id}/access/{target_user_id}", status_code=204)
def revoke_access(
    patient_id: str,
    target_user_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("admin")),
) -> None:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    revoke_patient_access(db, patient_id, target_user_id, user.user_id)

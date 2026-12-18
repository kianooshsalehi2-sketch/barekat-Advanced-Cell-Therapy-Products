"""Patient profile and patient-scoped access endpoints."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import (
    PSEUDONYMOUS_PATIENT_ID_PATTERN,
    PatientCreate,
    PatientResponse,
)
from barekat_cell_therapy.services import therapy
from barekat_cell_therapy.services.audit import write_audit
from barekat_cell_therapy.services.patient_access import (
    grant_patient_access,
    require_patient_access,
    revoke_patient_access,
)

router = APIRouter()


class PatientAccessGrantRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64, pattern=r"^USR_[A-Fa-f0-9]{10}$")
    permission: str = Field(default="read", pattern=r"^(read|manage)$")


@router.post("/patients/", response_model=PatientResponse, status_code=201)
def register_patient(
    payload: PatientCreate,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> PatientResponse:
    existing = therapy.get_patient(db, payload.patient_id)
    if existing is not None:
        require_patient_access(db, user, payload.patient_id)
        raise HTTPException(status_code=409, detail="Patient already exists")
    return therapy.create_patient(db, payload, actor_id=user.user_id if user else None)


@router.get("/patients/{patient_id}", response_model=PatientResponse)
def get_patient(
    patient_id: Annotated[str, Path(pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)],
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> PatientResponse:
    require_patient_access(db, user, patient_id, "read")
    patient = therapy.get_patient(db, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    write_audit(
        db, "patient.read", "patient", patient_id,
        actor_id=user.user_id if user else None,
    )
    return therapy.patient_to_response(patient)


@router.post("/patients/{patient_id}/access", status_code=201)
def grant_access(
    patient_id: Annotated[str, Path(pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)],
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
    patient_id: Annotated[str, Path(pattern=PSEUDONYMOUS_PATIENT_ID_PATTERN)],
    target_user_id: Annotated[str, Path(pattern=r"^USR_[A-Fa-f0-9]{10}$")],
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("admin")),
) -> Response:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    revoke_patient_access(db, patient_id, target_user_id, user.user_id)
    return Response(status_code=204)

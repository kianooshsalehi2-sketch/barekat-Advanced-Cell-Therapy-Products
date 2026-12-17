"""CAR design endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.models.patient import CarDesign
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import CarDesignRequest, CarDesignResponse
from barekat_cell_therapy.services.project_access import require_project_access
from barekat_cell_therapy.services.audit import write_audit
from barekat_cell_therapy.services import therapy

router = APIRouter()


@router.post("/designs/", response_model=CarDesignResponse, status_code=201)
def create_design(
    payload: CarDesignRequest,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> CarDesignResponse:
    project = require_project_access(db, payload.project_id, user, write=True)
    project_id = project.project_id if project else None
    try:
        return therapy.create_car_design(
            db, payload, actor_id=user.user_id if user else None, project_id=project_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/designs/{design_id}", response_model=CarDesignResponse)
def get_design(
    design_id: str,
    project_id: str | None = None,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> CarDesignResponse:
    project = require_project_access(db, project_id, user)
    query = db.query(CarDesign).filter(CarDesign.design_id == design_id)
    if project is not None:
        query = query.filter(CarDesign.project_id == project.project_id)
    row = query.first()
    if row is None:
        raise HTTPException(status_code=404, detail="Design not found")
    write_audit(
        db, "design.read", "car_design", design_id,
        actor_id=user.user_id if user else None, project_id=row.project_id,
    )
    return therapy.design_to_response(row)

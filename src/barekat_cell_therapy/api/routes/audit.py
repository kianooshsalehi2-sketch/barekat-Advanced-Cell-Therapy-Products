"""Project-scoped audit log endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.user import AuditLog, User
from barekat_cell_therapy.schemas import AuditLogResponse
from barekat_cell_therapy.services.project_access import require_project_access

router = APIRouter()


@router.get("/audit/", response_model=list[AuditLogResponse])
def list_audit(
    project_id: str | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("scientist")),
) -> list[AuditLogResponse]:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to review audit events")

    query = db.query(AuditLog)
    if user.role == "admin" and project_id is None:
        # Global user/workspace administration events remain administrator-only.
        pass
    else:
        project = require_project_access(db, project_id, user)
        query = query.filter(AuditLog.project_id == project.project_id)

    rows = query.order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 200)).all()
    return [
        AuditLogResponse(
            id=row.id,
            actor_id=row.actor_id,
            project_id=row.project_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            detail_json=row.detail_json,
            created_at=row.created_at,
        )
        for row in rows
    ]

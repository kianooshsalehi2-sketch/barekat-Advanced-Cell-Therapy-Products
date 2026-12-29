"""Audit log endpoints."""

import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.models.audit import AuditLog
from barekat_cell_therapy.schemas import AuditLogResponse
from barekat_cell_therapy.services.audit import _safe_detail, write_audit

router = APIRouter()


@router.get("/audit/", response_model=list[AuditLogResponse])
def list_audit(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
    responses = []
    for row in rows:
        try:
            stored_detail = json.loads(row.detail_json or "{}")
        except (TypeError, ValueError):
            stored_detail = {}
        # Re-sanitize legacy rows written before the audit allowlist was introduced.
        safe_detail = _safe_detail(stored_detail)
        responses.append(
            AuditLogResponse(
                id=row.id,
                actor_id=row.actor_id,
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                detail_json=json.dumps(safe_detail, ensure_ascii=False),
                created_at=row.created_at,
            )
        )
    write_audit(
        db,
        action="audit.read",
        resource_type="audit_log",
        actor_id=None,
        detail={"count": len(rows)},
    )
    return responses

"""Patient-scoped access control helpers."""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.models.patient import Patient
from barekat_cell_therapy.models.patient_access import PatientAccess
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.services.audit import write_audit


def require_patient_access(
    db: Session,
    user: User | None,
    patient_id: str,
    required_permission: str = "read",
) -> None:
    """Fail closed for authenticated deployments when no active patient grant exists."""
    if required_permission not in {"read", "manage"}:
        raise ValueError("Invalid required patient permission")
    if user is None:
        if get_settings().auth_required:
            raise HTTPException(status_code=401, detail="Authentication required")
        return

    patient_exists = db.query(Patient.patient_id).filter(Patient.patient_id == patient_id).first()
    if patient_exists is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    grant = (
        db.query(PatientAccess)
        .filter(
            PatientAccess.patient_id == patient_id,
            PatientAccess.user_id == user.user_id,
            PatientAccess.revoked_at.is_(None),
        )
        .first()
    )
    permission_ok = (
        grant is not None
        and grant.permission in {"read", "manage"}
        and (required_permission == "read" or grant.permission == "manage")
    )
    if not permission_ok:
        denial_reason = (
            "missing_patient_grant" if grant is None else "insufficient_patient_permission"
        )
        write_audit(
            db, "patient.access_denied", "patient", patient_id,
            actor_id=user.user_id, detail={"reason": denial_reason},
        )
        raise HTTPException(status_code=404, detail="Patient not found")


def grant_patient_access(
    db: Session, patient_id: str, user_id: str, granted_by: str, permission: str = "read"
) -> PatientAccess:
    if permission not in {"read", "manage"}:
        write_audit(
            db, "patient.access_grant_denied", "patient", patient_id,
            actor_id=granted_by, detail={"reason": "invalid_patient_permission"},
        )
        raise HTTPException(status_code=422, detail="Invalid patient permission")
    if user_id == granted_by:
        write_audit(
            db, "patient.access_grant_denied", "patient", patient_id,
            actor_id=granted_by,
            detail={"reason": "self_grant_attempt", "target_user_id": user_id},
        )
        raise HTTPException(
            status_code=403, detail="Self-granting patient access is not permitted"
        )
    if db.query(Patient).filter(Patient.patient_id == patient_id).first() is None:
        write_audit(
            db, "patient.access_grant_denied", "patient", patient_id,
            actor_id=granted_by, detail={"reason": "patient_not_found"},
        )
        raise HTTPException(status_code=404, detail="Patient not found")
    target = db.query(User).filter(User.user_id == user_id, User.is_active.is_(True)).first()
    if target is None:
        write_audit(
            db, "patient.access_grant_denied", "patient", patient_id,
            actor_id=granted_by,
            detail={"reason": "inactive_target_user", "target_user_id": user_id},
        )
        raise HTTPException(status_code=404, detail="Active user not found")

    grant = (
        db.query(PatientAccess)
        .filter(PatientAccess.patient_id == patient_id, PatientAccess.user_id == user_id)
        .first()
    )
    if grant is None:
        grant = PatientAccess(
            patient_id=patient_id, user_id=user_id, permission=permission, granted_by=granted_by
        )
        db.add(grant)
    else:
        grant.permission = permission
        grant.granted_by = granted_by
        grant.revoked_at = None
    write_audit(
        db,
        "patient.access_granted",
        "patient",
        patient_id,
        actor_id=granted_by,
        detail={"target_user_id": user_id, "permission": permission},
        commit=False,
    )
    try:
        # Keep the authorization change and its audit event in one DB transaction.
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(grant)
    return grant


def revoke_patient_access(db: Session, patient_id: str, user_id: str, revoked_by: str) -> None:
    grant = (
        db.query(PatientAccess)
        .filter(
            PatientAccess.patient_id == patient_id,
            PatientAccess.user_id == user_id,
            PatientAccess.revoked_at.is_(None),
        )
        .first()
    )
    if grant is None:
        write_audit(
            db, "patient.access_revoke_denied", "patient", patient_id,
            actor_id=revoked_by,
            detail={"reason": "no_active_patient_grant", "target_user_id": user_id},
        )
        raise HTTPException(status_code=404, detail="Active patient grant not found")
    grant.revoked_at = datetime.now(timezone.utc)
    write_audit(
        db,
        "patient.access_revoked",
        "patient",
        patient_id,
        actor_id=revoked_by,
        detail={"target_user_id": user_id},
        commit=False,
    )
    try:
        # Revocation must never persist without the corresponding audit event.
        db.commit()
    except Exception:
        db.rollback()
        raise

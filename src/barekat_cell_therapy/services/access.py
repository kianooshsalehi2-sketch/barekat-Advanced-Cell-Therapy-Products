"""Resource-level authorization helpers. Existing ownerless records are admin-only."""

from sqlalchemy.orm import Session

from barekat_cell_therapy.models.patient import BatchJob, Patient
from barekat_cell_therapy.models.user import User


def _active_actor(db: Session, actor_id: str | None) -> User:
    if not actor_id:
        raise ValueError("Resource not found")
    actor = db.query(User).filter(User.user_id == actor_id).first()
    if actor is None or not actor.is_active:
        raise ValueError("Resource not found")
    return actor


def ensure_patient_access(db: Session, patient: Patient, actor_id: str | None) -> None:
    """Allow the patient creator or an administrator; mask unauthorized IDs as not found."""
    actor = _active_actor(db, actor_id)
    if actor.role == "admin":
        return
    if patient.created_by_user_id is None or patient.created_by_user_id != actor.user_id:
        raise ValueError("Resource not found")


def ensure_job_access(db: Session, job: BatchJob, actor_id: str | None) -> None:
    """Allow the job creator or an administrator; historical ownerless jobs are admin-only."""
    actor = _active_actor(db, actor_id)
    if actor.role == "admin":
        return
    if job.created_by_user_id is None or job.created_by_user_id != actor.user_id:
        raise ValueError("Resource not found")

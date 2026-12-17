"""Central project-scope authorization for user-owned research data."""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from barekat_cell_therapy.models.project import Project
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.models.workspace import Workspace


def require_project_access(
    db: Session, project_id: str | None, user: User | None, *, write: bool = False
) -> Project | None:
    """Return an active project only when the caller owns its workspace.

    Anonymous development-mode requests may omit project_id for synthetic-only
    legacy tests. Authenticated requests are always project-scoped.
    """
    if user is None:
        if project_id is None:
            return None
        raise HTTPException(status_code=401, detail="Sign in to access research projects")
    if not project_id:
        raise HTTPException(status_code=422, detail="project_id is required")
    project = db.query(Project).filter(Project.project_id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    workspace = db.query(Workspace).filter(
        Workspace.workspace_id == project.workspace_id
    ).first()
    if workspace is None or (
        workspace.owner_user_id != user.user_id and user.role != "admin"
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    if write and (project.status != "active" or workspace.status != "active"):
        raise HTTPException(status_code=409, detail="Archived projects are read-only")
    return project

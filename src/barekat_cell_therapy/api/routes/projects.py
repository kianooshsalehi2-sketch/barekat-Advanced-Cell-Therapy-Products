"""Workspace-scoped research project lifecycle endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.project import Project
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.models.workspace import Workspace
from barekat_cell_therapy.schemas import ProjectCreate, ProjectResponse, ProjectUpdate
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()


def _actor(user: User | None) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to access projects")
    return user


def _workspace(db: Session, workspace_id: str, actor: User) -> Workspace:
    row = db.query(Workspace).filter(Workspace.workspace_id == workspace_id).first()
    if row is None or (row.owner_user_id != actor.user_id and actor.role != "admin"):
        raise HTTPException(status_code=404, detail="Workspace not found")
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Archived workspaces cannot contain active projects")
    return row


def _project(db: Session, project_id: str, actor: User, *, write: bool = False) -> Project:
    row = db.query(Project).filter(Project.project_id == project_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Project not found")
    workspace = db.query(Workspace).filter(
        Workspace.workspace_id == row.workspace_id
    ).first()
    if workspace is None or (workspace.owner_user_id != actor.user_id and actor.role != "admin"):
        raise HTTPException(status_code=404, detail="Project not found")
    if write and workspace.status != "active":
        raise HTTPException(status_code=409, detail="Archived workspaces are read-only")
    return row


def _response(row: Project) -> ProjectResponse:
    return ProjectResponse(
        project_id=row.project_id,
        workspace_id=row.workspace_id,
        name=row.name,
        description=row.description,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post("/projects", response_model=ProjectResponse, status_code=201)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> ProjectResponse:
    actor = _actor(user)
    _workspace(db, payload.workspace_id, actor)
    row = Project(
        project_id=f"PRJ_{uuid.uuid4().hex[:12].upper()}",
        workspace_id=payload.workspace_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        status="active",
    )
    if len(row.name) < 2:
        raise HTTPException(status_code=422, detail="Project name must contain at least 2 characters")
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project name already exists in this workspace") from exc
    db.refresh(row)
    write_audit(
        db, "project.create", "project", row.project_id,
        actor_id=actor.user_id, detail={"workspace_id": row.workspace_id, "name": row.name},
        project_id=row.project_id,
    )
    return _response(row)


@router.get("/projects", response_model=list[ProjectResponse])
def list_projects(
    workspace_id: str,
    include_archived: bool = False,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> list[ProjectResponse]:
    actor = _actor(user)
    _workspace(db, workspace_id, actor)
    query = db.query(Project).filter(Project.workspace_id == workspace_id)
    if not include_archived:
        query = query.filter(Project.status == "active")
    return [_response(row) for row in query.order_by(Project.created_at.desc()).all()]


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> ProjectResponse:
    return _response(_project(db, project_id, _actor(user)))


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> ProjectResponse:
    actor = _actor(user)
    row = _project(db, project_id, actor, write=True)
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Archived projects cannot be edited")
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        name = (changes["name"] or "").strip()
        if len(name) < 2:
            raise HTTPException(status_code=422, detail="Project name must contain at least 2 characters")
        row.name = name
    if "description" in changes:
        row.description = (changes["description"] or "").strip()
    if not changes:
        raise HTTPException(status_code=422, detail="At least one field must be updated")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Project name already exists in this workspace") from exc
    db.refresh(row)
    write_audit(
        db, "project.update", "project", row.project_id,
        actor_id=actor.user_id, project_id=row.project_id,
    )
    return _response(row)


@router.delete("/projects/{project_id}", response_model=ProjectResponse)
def archive_project(
    project_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> ProjectResponse:
    actor = _actor(user)
    row = _project(db, project_id, actor, write=True)
    if row.status == "archived":
        raise HTTPException(status_code=409, detail="Project is already archived")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    write_audit(
        db, "project.archive", "project", row.project_id,
        actor_id=actor.user_id, project_id=row.project_id,
    )
    return _response(row)

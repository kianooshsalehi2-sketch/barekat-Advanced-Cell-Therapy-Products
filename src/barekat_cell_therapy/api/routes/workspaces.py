"""Research workspace metadata endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import require_role
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.models.workspace import Workspace
from barekat_cell_therapy.schemas import WorkspaceCreate, WorkspaceResponse, WorkspaceUpdate
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()


def _identity(user: User | None) -> User:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to access research workspaces",
        )
    return user


def _visible_workspace(db: Session, workspace_id: str, user: User) -> Workspace:
    workspace = (
        db.query(Workspace)
        .filter(Workspace.workspace_id == workspace_id)
        .first()
    )
    if workspace is None or (workspace.owner_user_id != user.user_id and user.role != "admin"):
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


def _response(row: Workspace) -> WorkspaceResponse:
    return WorkspaceResponse(
        workspace_id=row.workspace_id,
        owner_user_id=row.owner_user_id,
        name=row.name,
        description=row.description,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.post("/workspaces", response_model=WorkspaceResponse, status_code=201)
def create_workspace(
    payload: WorkspaceCreate,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> WorkspaceResponse:
    owner = _identity(user)
    row = Workspace(
        workspace_id=f"WSP_{uuid.uuid4().hex[:12].upper()}",
        owner_user_id=owner.user_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        status="active",
    )
    if len(row.name) < 2:
        raise HTTPException(status_code=422, detail="Workspace name must contain at least 2 characters")
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Workspace name already exists for this owner") from exc
    db.refresh(row)
    write_audit(
        db, "workspace.create", "workspace", row.workspace_id,
        actor_id=owner.user_id, detail={"name": row.name},
    )
    return _response(row)


@router.get("/workspaces", response_model=list[WorkspaceResponse])
def list_workspaces(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> list[WorkspaceResponse]:
    actor = _identity(user)
    query = db.query(Workspace)
    if actor.role != "admin":
        query = query.filter(Workspace.owner_user_id == actor.user_id)
    if not include_archived:
        query = query.filter(Workspace.status == "active")
    rows = query.order_by(Workspace.created_at.desc(), Workspace.workspace_id.asc()).all()
    return [_response(row) for row in rows]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
def get_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("viewer")),
) -> WorkspaceResponse:
    actor = _identity(user)
    return _response(_visible_workspace(db, workspace_id, actor))


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdate,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> WorkspaceResponse:
    actor = _identity(user)
    row = _visible_workspace(db, workspace_id, actor)
    if row.status != "active":
        raise HTTPException(status_code=409, detail="Archived workspaces cannot be edited")
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        name = (changes["name"] or "").strip()
        if len(name) < 2:
            raise HTTPException(status_code=422, detail="Workspace name must contain at least 2 characters")
        row.name = name
    if "description" in changes:
        row.description = (changes["description"] or "").strip()
    if not changes:
        raise HTTPException(status_code=422, detail="At least one field must be updated")
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Workspace name already exists for this owner") from exc
    db.refresh(row)
    write_audit(
        db, "workspace.update", "workspace", row.workspace_id,
        actor_id=actor.user_id, detail=changes,
    )
    return _response(row)


@router.delete("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
def archive_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(require_role("clinician")),
) -> WorkspaceResponse:
    actor = _identity(user)
    row = _visible_workspace(db, workspace_id, actor)
    if row.status == "archived":
        raise HTTPException(status_code=409, detail="Workspace is already archived")
    row.status = "archived"
    db.commit()
    db.refresh(row)
    write_audit(
        db, "workspace.archive", "workspace", row.workspace_id,
        actor_id=actor.user_id,
    )
    return _response(row)

"""Auth endpoints."""

import uuid
from hmac import compare_digest

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import get_current_user, get_optional_user
from barekat_cell_therapy.core.rate_limit import enforce_login_rate_limit
from barekat_cell_therapy.core.security import (
    create_access_token, hash_password, needs_rehash, verify_password,
)
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import (
    AdminUserCreate, TokenResponse, UserLogin, UserRegister, UserResponse,
    UserRoleUpdate, UserStatusUpdate,
)
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register(
    payload: UserRegister,
    db: Session = Depends(get_db),
    caller: User | None = Depends(get_optional_user),
    bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
) -> UserResponse:
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    # A first anonymous registration must never be able to self-assign admin.
    # The first administrator requires an operator-provisioned bootstrap secret.
    bootstrap = db.query(User).count() == 0
    caller_is_admin = caller is not None and caller.role == "admin"
    configured_bootstrap_token = get_settings().bootstrap_admin_token
    valid_bootstrap = bool(
        bootstrap
        and configured_bootstrap_token
        and bootstrap_token
        and compare_digest(bootstrap_token, configured_bootstrap_token)
    )
    role = payload.role if (caller_is_admin or valid_bootstrap) else "viewer"
    user = User(
        user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    write_audit(db, "user.register", "user", user.user_id, actor_id=user.user_id)
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: UserLogin,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    enforce_login_rate_limit(request, payload.email)
    user = db.query(User).filter(User.email == payload.email).first()
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.hashed_password)
    ):
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    # Upgrade a legacy hash after successful verification, without interrupting login.
    if needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)
        db.add(user)
        db.commit()
        db.refresh(user)

    token = create_access_token(user.user_id, user.role, user.email)
    write_audit(db, "user.login", "user", user.user_id, actor_id=user.user_id)
    return TokenResponse(access_token=token, role=user.role, user_id=user.user_id)


@router.get("/auth/me", response_model=UserResponse)
def me(user: User | None = Depends(get_current_user)) -> UserResponse:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
    )


def require_admin_directory_access(
    user: User | None = Depends(get_current_user),
) -> User:
    """Require an authenticated administrator even when development auth is optional."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator authentication required",
        )
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required",
        )
    return user


@router.get("/auth/users", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin_directory_access),
) -> list[UserResponse]:
    """Return a minimal user directory to administrators; never expose password hashes."""
    rows = db.query(User).order_by(User.email.asc()).all()
    return [
        UserResponse(
            user_id=row.user_id,
            email=row.email,
            full_name=row.full_name,
            role=row.role,
            is_active=row.is_active,
        )
        for row in rows
    ]



@router.post("/auth/users", response_model=UserResponse, status_code=201)
def create_managed_user(
    payload: AdminUserCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin_directory_access),
) -> UserResponse:
    """Create an account with an explicit role; administrator access is mandatory."""
    email = payload.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=422, detail="A valid email address is required")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    write_audit(
        db, "user.admin_create", "user", user.user_id,
        actor_id=actor.user_id, detail={"role": user.role},
    )
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
    )


def _active_admins(db: Session) -> list[User]:
    return (
        db.query(User)
        .filter(User.role == "admin", User.is_active.is_(True))
        .with_for_update()
        .all()
    )


@router.patch("/auth/users/{user_id}/status", response_model=UserResponse)
def set_user_status(
    user_id: str,
    payload: UserStatusUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin_directory_access),
) -> UserResponse:
    target = db.query(User).filter(User.user_id == user_id).with_for_update().first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.user_id == actor.user_id and not payload.is_active:
        raise HTTPException(status_code=409, detail="Administrators cannot deactivate their own account")
    if target.is_active and not payload.is_active and target.role == "admin":
        if len(_active_admins(db)) <= 1:
            raise HTTPException(status_code=409, detail="The last active administrator cannot be deactivated")
    if target.is_active == payload.is_active:
        return UserResponse(
            user_id=target.user_id, email=target.email, full_name=target.full_name,
            role=target.role, is_active=target.is_active,
        )

    target.is_active = payload.is_active
    db.commit()
    db.refresh(target)
    write_audit(
        db, "user.admin_status_change", "user", target.user_id,
        actor_id=actor.user_id, detail={"is_active": target.is_active},
    )
    return UserResponse(
        user_id=target.user_id, email=target.email, full_name=target.full_name,
        role=target.role, is_active=target.is_active,
    )


@router.patch("/auth/users/{user_id}/role", response_model=UserResponse)
def set_user_role(
    user_id: str,
    payload: UserRoleUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(require_admin_directory_access),
) -> UserResponse:
    target = db.query(User).filter(User.user_id == user_id).with_for_update().first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.user_id == actor.user_id and target.role == "admin" and payload.role != "admin":
        raise HTTPException(status_code=409, detail="Administrators cannot remove their own administrator role")
    if target.is_active and target.role == "admin" and payload.role != "admin":
        if len(_active_admins(db)) <= 1:
            raise HTTPException(status_code=409, detail="The last active administrator cannot be demoted")
    if target.role == payload.role:
        return UserResponse(
            user_id=target.user_id, email=target.email, full_name=target.full_name,
            role=target.role, is_active=target.is_active,
        )

    previous_role = target.role
    target.role = payload.role
    db.commit()
    db.refresh(target)
    write_audit(
        db, "user.admin_role_change", "user", target.user_id,
        actor_id=actor.user_id, detail={"from": previous_role, "to": target.role},
    )
    return UserResponse(
        user_id=target.user_id, email=target.email, full_name=target.full_name,
        role=target.role, is_active=target.is_active,
    )

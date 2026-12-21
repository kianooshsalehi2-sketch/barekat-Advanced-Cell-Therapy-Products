"""Auth endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import get_current_user, get_optional_user
from barekat_cell_therapy.core.security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from barekat_cell_therapy.core.rate_limit import clear_login_rate_limit, enforce_login_rate_limit
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import TokenResponse, UserLogin, UserRegister, UserResponse
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register(
    payload: UserRegister,
    db: Session = Depends(get_db),
    caller: User | None = Depends(get_optional_user),
) -> UserResponse:
    settings = get_settings()
    caller_is_admin = caller is not None and caller.role == "admin"

    # Never infer bootstrap privileges from an empty users table. The initial administrator
    # is provisioned out-of-band by scripts/create_admin.py under a database transaction.
    if caller_is_admin:
        role = payload.role
    elif settings.allow_self_registration:
        # Public self-registration can never grant an elevated role.
        role = "viewer"
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is disabled; an administrator must provision this account",
        )

    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=role,
    )
    db.add(user)
    write_audit(
        db,
        "user.register",
        "user",
        user.user_id,
        actor_id=caller.user_id if caller is not None else user.user_id,
    )
    db.commit()
    db.refresh(user)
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
    if user is None or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")

    # Upgrade legacy 120k-iteration hashes after successful authentication.
    if password_needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)
        db.add(user)

    write_audit(db, "user.login", "user", user.user_id, actor_id=user.user_id)
    db.commit()
    clear_login_rate_limit(request, payload.email)
    token = create_access_token(user.user_id, user.role, user.email)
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

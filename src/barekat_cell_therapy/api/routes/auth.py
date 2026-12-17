"""Auth endpoints."""

import secrets
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import get_current_user, get_optional_user
from barekat_cell_therapy.core.security import (
    create_access_token,
    hash_password,
    MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS,
    burn_password_work,
    password_hash_iteration_count,
    password_hash_needs_upgrade,
    verify_password,
)
from barekat_cell_therapy.models.user import User
from barekat_cell_therapy.schemas import TokenResponse, UserLogin, UserRegister, UserResponse
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()

# Constant-cost verifier used for unknown accounts and malformed stored hashes.
_DUMMY_PASSWORD_HASH = hash_password(
    "cellforge-invalid-login-dummy-password", salt="cellforge-auth-dummy-salt"
)


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register(
    payload: UserRegister,
    db: Session = Depends(get_db),
    caller: User | None = Depends(get_optional_user),
    bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
) -> UserResponse:
    # Serialize account bootstrap on PostgreSQL so two concurrent first registrations
    # cannot both observe an empty users table and create separate administrators.
    bind = db.get_bind()
    if bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)"),
            {"lock_id": 1_129_270_604},
        )

    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    # Only the initial bootstrap account or an authenticated admin can assign a role.
    bootstrap = db.query(User).count() == 0
    settings = get_settings()
    if bootstrap and settings.app_env in {"staging", "production"}:
        expected = settings.bootstrap_admin_token
        if (
            not bootstrap_token
            or not expected
            or not secrets.compare_digest(bootstrap_token, expected)
        ):
            raise HTTPException(status_code=403, detail="Bootstrap authorization required")
        if payload.role != "admin":
            raise HTTPException(status_code=403, detail="Initial account must be an administrator")
    caller_is_admin = caller is not None and caller.role == "admin"
    if (
        settings.app_env in {"staging", "production"}
        and not bootstrap
        and not caller_is_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="New accounts require an administrator invitation",
        )
    role = payload.role if (bootstrap or caller_is_admin) else "viewer"
    user = User(
        user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
        email=email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=role,
    )
    try:
        db.add(user)
        write_audit(
            db,
            "user.register",
            "user",
            user.user_id,
            actor_id=user.user_id,
            commit=False,
        )
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email or user identifier already registered") from exc
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: UserLogin, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    candidate_hash = user.hashed_password if user is not None else _DUMMY_PASSWORD_HASH
    password_valid = verify_password(payload.password, candidate_hash)
    if user is None or not user.is_active or not password_valid:
        # Equalize failed-login KDF work for missing, legacy, malformed and current hashes.
        spent_iterations = password_hash_iteration_count(candidate_hash)
        burn_password_work(
            payload.password,
            max(0, MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS - spent_iterations),
        )
        # Record failure without persisting submitted email/password or IP.
        write_audit(
            db, "auth.login_failed", "auth", actor_id=None,
            detail={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if password_hash_needs_upgrade(user.hashed_password):
        user.hashed_password = hash_password(payload.password)
        db.add(user)
        db.commit()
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

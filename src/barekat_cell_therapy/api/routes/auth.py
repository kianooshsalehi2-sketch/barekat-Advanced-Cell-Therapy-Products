"""Auth endpoints."""

import secrets
import uuid

import anyio
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.rbac import get_current_user, get_optional_user, require_role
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
from barekat_cell_therapy.schemas import (
    HumanChallengeResponse,
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
)
from barekat_cell_therapy.services.human_challenge import HumanChallengeStore, HumanChallengeUnavailable
from barekat_cell_therapy.services.audit import write_audit

router = APIRouter()

# Constant-cost verifier used for unknown accounts and malformed stored hashes.
_DUMMY_PASSWORD_HASH = hash_password(
    "cellforge-invalid-login-dummy-password", salt="cellforge-auth-dummy-salt"
)


def _get_human_challenge_store(request: Request) -> HumanChallengeStore:
    store = getattr(request.app.state, "human_challenge_store", None)
    if store is None:
        settings = get_settings()
        store = HumanChallengeStore(
            secret_key=settings.secret_key,
            redis_client=getattr(request.app.state, "auth_rate_limit_redis", None),
            require_redis=settings.app_env in {"staging", "production"},
        )
        request.app.state.human_challenge_store = store
    return store


async def _verify_human_challenge(
    request: Request,
    challenge_id: str | None,
    answer: str | None,
) -> None:
    if not challenge_id or answer is None:
        raise HTTPException(
            status_code=400,
            detail="Human verification is required. Request a new challenge.",
        )
    store = _get_human_challenge_store(request)
    try:
        valid = await store.consume(challenge_id, answer)
    except HumanChallengeUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Human verification is temporarily unavailable.",
            headers={"Retry-After": "30"},
        ) from exc
    if not valid:
        raise HTTPException(
            status_code=400,
            detail="Human verification failed or expired. Request a new challenge.",
        )


@router.get("/auth/challenge", response_model=HumanChallengeResponse)
async def create_human_challenge(request: Request) -> HumanChallengeResponse:
    """Issue a short-lived, single-use arithmetic challenge for anonymous auth."""
    store = _get_human_challenge_store(request)
    try:
        challenge = await store.issue()
    except HumanChallengeUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Human verification is temporarily unavailable.",
            headers={"Retry-After": "30"},
        ) from exc
    return HumanChallengeResponse(**challenge)


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register(
    payload: UserRegister,
    request: Request,
    db: Session = Depends(get_db),
    caller: User | None = Depends(get_optional_user),
    bootstrap_token: str | None = Header(default=None, alias="X-Bootstrap-Token"),
    human_challenge_id: str | None = Header(default=None, alias="X-Human-Challenge-ID"),
    human_challenge_answer: str | None = Header(default=None, alias="X-Human-Challenge-Answer"),
) -> UserResponse:
    email = payload.email.strip().lower()
    settings = get_settings()
    bootstrap = db.query(User).count() == 0
    caller_is_admin = caller is not None and caller.is_active and caller.role == "admin"

    # Decide whether this caller may register before querying the submitted email.
    # Otherwise a 409/403 difference lets unauthenticated callers enumerate accounts.
    if bootstrap:
        if settings.app_env in {"staging", "production"}:
            expected = settings.bootstrap_admin_token
            if (
                not bootstrap_token
                or not expected
                or not secrets.compare_digest(bootstrap_token, expected)
            ):
                raise HTTPException(status_code=403, detail="Bootstrap authorization required")
            if payload.role != "admin":
                raise HTTPException(status_code=403, detail="Initial account must be an administrator")
        role = payload.role
    elif caller_is_admin:
        role = payload.role
    elif settings.registration_enabled:
        role = "viewer"
    else:
        raise HTTPException(status_code=403, detail="Public registration is disabled")

    if not caller_is_admin:
        anyio.from_thread.run(_verify_human_challenge, request, human_challenge_id, human_challenge_answer)

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email or user identifier already registered")
    user = User(
        user_id=f"USR_{uuid.uuid4().hex[:10].upper()}",
        email=email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=role,
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email or user identifier already registered") from exc
    write_audit(db, "user.register", "user", user.user_id, actor_id=user.user_id)
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
    )


@router.get("/auth/users", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    caller: User | None = Depends(require_role("admin")),
) -> list[UserResponse]:
    """Return a minimal account directory to administrators only."""
    # Keep this endpoint fail-closed in development configurations where
    # require_role permits anonymous access for ordinary local API testing.
    if caller is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    users = db.query(User).order_by(User.email.asc()).all()
    write_audit(db, "user.directory_read", "user_directory", actor_id=caller.user_id)
    return [
        UserResponse(
            user_id=user.user_id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active,
        )
        for user in users
    ]


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: UserLogin,
    request: Request,
    db: Session = Depends(get_db),
    human_challenge_id: str | None = Header(default=None, alias="X-Human-Challenge-ID"),
    human_challenge_answer: str | None = Header(default=None, alias="X-Human-Challenge-Answer"),
) -> TokenResponse:
    anyio.from_thread.run(_verify_human_challenge, request, human_challenge_id, human_challenge_answer)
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
    token = create_access_token(user.user_id, user.role, user.email, user.token_version)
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


@router.post("/auth/logout", status_code=204)
def logout(
    user: User | None = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke every previously issued access token for this account."""
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    user.token_version = int(user.token_version or 0) + 1
    db.add(user)
    db.commit()
    write_audit(db, "user.logout", "user", user.user_id, actor_id=user.user_id)
    return Response(status_code=204)

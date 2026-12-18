"""Simple RBAC for clinical and operational roles."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from barekat_cell_therapy.core.database import get_db
from barekat_cell_therapy.core.security import TokenDecodeError, verify_access_token
from barekat_cell_therapy.models.user import User

bearer = HTTPBearer(auto_error=False)

ROLE_HIERARCHY = {
    "viewer": 1,
    "clinician": 2,
    "scientist": 3,
    "admin": 4,
}


def _resolve_active_user(token: str, db: Session) -> User:
    try:
        payload = verify_access_token(token)
    except TokenDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.query(User).filter(User.user_id == payload["sub"]).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive account",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token_version = payload.get("ver", 0)
    current_version = getattr(user, "token_version", 0)
    if (
        isinstance(token_version, bool)
        or not isinstance(token_version, int)
        or token_version < 0
        or token_version != int(current_version or 0)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """Resolve the database-backed identity; role claims in JWT are never authoritative."""
    from barekat_cell_therapy.core.config import get_settings

    if credentials is None:
        if get_settings().auth_required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None
    return _resolve_active_user(credentials.credentials, db)


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """Optional identity for public registration; supplied invalid tokens are rejected."""
    if credentials is None:
        return None
    return _resolve_active_user(credentials.credentials, db)


def require_role(min_role: str):
    def _dep(user: User | None = Depends(get_current_user)) -> User | None:
        from barekat_cell_therapy.core.config import get_settings

        if user is None and not get_settings().auth_required:
            return None
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        required_level = ROLE_HIERARCHY.get(min_role)
        actual_level = ROLE_HIERARCHY.get(user.role, 0)
        if required_level is None or actual_level < required_level:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return _dep

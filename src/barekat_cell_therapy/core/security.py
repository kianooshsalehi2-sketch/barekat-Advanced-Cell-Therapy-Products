"""Security helpers: versioned PBKDF2-HMAC-SHA256 password hashes and JWT validation."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from barekat_cell_therapy.core.config import get_settings

ALGORITHM = "HS256"
PASSWORD_HASH_ALGORITHM = "pbkdf2_sha256"
PASSWORD_HASH_ITERATIONS = 600_000
LEGACY_PASSWORD_HASH_ITERATIONS = 120_000
MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS = 1_000_000


def hash_password(password: str, salt: str | None = None) -> str:
    """Create a versioned hash; algorithm and work factor travel with the stored hash."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PASSWORD_HASH_ITERATIONS
    )
    return f"{PASSWORD_HASH_ALGORITHM}${PASSWORD_HASH_ITERATIONS}${salt}${digest.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify both current and legacy hashes without accepting attacker-chosen costs."""
    try:
        if not isinstance(hashed_password, str):
            return False
        parts = hashed_password.split("$")
        if len(parts) == 4 and parts[0] == PASSWORD_HASH_ALGORITHM:
            iterations = int(parts[1])
            salt, expected_digest = parts[2], parts[3]
            if not LEGACY_PASSWORD_HASH_ITERATIONS <= iterations <= MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS:
                return False
        elif len(parts) == 2:
            # Backward compatibility: prior releases stored salt$digest at 120k iterations.
            salt, expected_digest = parts
            iterations = LEGACY_PASSWORD_HASH_ITERATIONS
        else:
            return False
        if not salt or len(expected_digest) != 64:
            return False
        check = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), iterations
        ).hex()
    except (AttributeError, TypeError, ValueError, UnicodeError):
        return False
    return secrets.compare_digest(check, expected_digest)


def password_hash_iteration_count(hashed_password: str) -> int:
    """Return the KDF work already spent by verify_password for this hash, or zero."""
    try:
        if not isinstance(hashed_password, str):
            return 0
        parts = hashed_password.split("$")
        if len(parts) == 4 and parts[0] == PASSWORD_HASH_ALGORITHM:
            iterations = int(parts[1])
            if (
                LEGACY_PASSWORD_HASH_ITERATIONS <= iterations <= MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS
                and parts[2]
                and len(parts[3]) == 64
            ):
                return iterations
            return 0
        if len(parts) == 2 and parts[0] and len(parts[1]) == 64:
            return LEGACY_PASSWORD_HASH_ITERATIONS
        return 0
    except (AttributeError, TypeError, ValueError):
        return 0


def burn_password_work(password: str, iterations: int) -> None:
    """Spend the requested PBKDF2 work to normalize login failure timing."""
    if iterations <= 0:
        return
    hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), b"cellforge-login-timing-padding", iterations
    )

def password_hash_is_well_formed(hashed_password: str) -> bool:
    """Check stored hash syntax and work factor before a timing-padding decision."""
    try:
        if not isinstance(hashed_password, str):
            return False
        parts = hashed_password.split("$")
        if len(parts) == 4 and parts[0] == PASSWORD_HASH_ALGORITHM:
            iterations = int(parts[1])
            salt, digest = parts[2], parts[3]
            return (
                bool(salt)
                and LEGACY_PASSWORD_HASH_ITERATIONS <= iterations <= MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS
                and len(digest) == 64
                and all(char in "0123456789abcdef" for char in digest.lower())
            )
        if len(parts) == 2:
            salt, digest = parts
            return (
                bool(salt)
                and len(digest) == 64
                and all(char in "0123456789abcdef" for char in digest.lower())
            )
        return False
    except (AttributeError, TypeError, ValueError):
        return False


def password_hash_needs_upgrade(hashed_password: str) -> bool:
    """Return whether a valid legacy/lower-cost format should be upgraded on login."""
    try:
        parts = hashed_password.split("$")
        return not (
            len(parts) == 4
            and parts[0] == PASSWORD_HASH_ALGORITHM
            and int(parts[1]) == PASSWORD_HASH_ITERATIONS
        )
    except (AttributeError, TypeError, ValueError):
        return True


def create_access_token(user_id: str, role: str, email: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": user_id,
        "role": role,
        "email": email,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


class TokenDecodeError(Exception):
    pass


def verify_access_token(token: str) -> dict:
    """Verify signature, expiry, and required identity claims before RBAC lookup."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenDecodeError("Invalid or expired token") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("sub"), str) or not payload["sub"].strip():
        raise TokenDecodeError("Invalid or expired token")
    return payload

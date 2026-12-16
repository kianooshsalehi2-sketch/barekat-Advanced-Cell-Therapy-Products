"""Security: JWT and versioned PBKDF2 password hashing."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from barekat_cell_therapy.core.config import get_settings

ALGORITHM = "HS256"
PASSWORD_HASH_SCHEME = "pbkdf2_sha256"
PASSWORD_HASH_ITERATIONS = 600_000
LEGACY_PASSWORD_HASH_ITERATIONS = 120_000
MIN_ACCEPTED_PASSWORD_HASH_ITERATIONS = 120_000
MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS = 2_000_000
PASSWORD_SALT_BYTES = 16
MAX_PASSWORD_BYTES = 512


def hash_password(password: str, salt: str | None = None) -> str:
    """Create a versioned PBKDF2-SHA256 hash for new passwords."""
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError("Password exceeds the maximum supported byte length")
    salt = salt or secrets.token_hex(PASSWORD_SALT_BYTES)
    if not salt or len(salt) > 128:
        raise ValueError("Password salt is invalid")
    digest = hashlib.pbkdf2_hmac(
        "sha256", encoded, salt.encode("utf-8"), PASSWORD_HASH_ITERATIONS
    )
    return "$".join(
        (PASSWORD_HASH_SCHEME, str(PASSWORD_HASH_ITERATIONS), salt, digest.hex())
    )


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify versioned hashes and legacy 120k-iteration hashes safely."""
    try:
        encoded = plain_password.encode("utf-8")
        if len(encoded) > MAX_PASSWORD_BYTES:
            return False
        parts = hashed_password.split("$")
        if len(parts) == 4 and parts[0] == PASSWORD_HASH_SCHEME:
            iterations = int(parts[1])
            salt, expected_hex = parts[2], parts[3]
            if not (
                MIN_ACCEPTED_PASSWORD_HASH_ITERATIONS
                <= iterations
                <= MAX_ACCEPTED_PASSWORD_HASH_ITERATIONS
            ):
                return False
        elif len(parts) == 2:
            # Existing accounts were created with 120k PBKDF2-HMAC-SHA256 iterations.
            salt, expected_hex = parts
            iterations = LEGACY_PASSWORD_HASH_ITERATIONS
        else:
            return False

        if not salt or len(salt) > 128:
            return False
        expected = bytes.fromhex(expected_hex)
        if len(expected) != hashlib.sha256().digest_size:
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", encoded, salt.encode("utf-8"), iterations
        )
        return secrets.compare_digest(actual, expected)
    except (TypeError, ValueError, UnicodeError):
        return False


def needs_rehash(hashed_password: str) -> bool:
    """Return true for legacy hashes or hashes below the current work factor."""
    try:
        parts = hashed_password.split("$")
        return not (
            len(parts) == 4
            and parts[0] == PASSWORD_HASH_SCHEME
            and int(parts[1]) == PASSWORD_HASH_ITERATIONS
        )
    except (TypeError, ValueError):
        return True


def create_access_token(user_id: str, role: str, email: str) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": user_id, "role": role, "email": email, "exp": expire}
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


class TokenDecodeError(Exception):
    pass


def verify_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise TokenDecodeError("Invalid or expired token") from exc

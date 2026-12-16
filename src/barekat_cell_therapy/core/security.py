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
PASSWORD_SALT_BYTES = 16


def hash_password(password: str, salt: str | None = None) -> str:
    """Create a versioned PBKDF2-SHA256 hash for new passwords."""
    salt = salt or secrets.token_hex(PASSWORD_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PASSWORD_HASH_ITERATIONS
    )
    return "pbkdf2_sha256$600000$" + salt + "$" + digest.hex()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify current versioned hashes and legacy 120k-iteration hashes."""
    try:
        parts = hashed_password.split("$")
        if len(parts) == 4 and parts[0] == PASSWORD_HASH_SCHEME:
            iterations = int(parts[1])
            salt, expected_hex = parts[2], parts[3]
            if iterations < PASSWORD_HASH_ITERATIONS or iterations > 2_000_000:
                return False
        elif len(parts) == 2:
            salt, expected_hex = parts
            iterations = LEGACY_PASSWORD_HASH_ITERATIONS
        else:
            return False

        expected = bytes.fromhex(expected_hex)
        if len(expected) != hashlib.sha256().digest_size or not salt:
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), iterations
        )
        return secrets.compare_digest(actual, expected)
    except (TypeError, ValueError, UnicodeError):
        return False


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

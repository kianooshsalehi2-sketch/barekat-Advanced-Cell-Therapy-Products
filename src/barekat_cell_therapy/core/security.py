"""Password hashing and JWT helpers with versioned password hashes."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from barekat_cell_therapy.core.config import get_settings

ALGORITHM = "HS256"
PBKDF2_ITERATIONS = 600_000
LEGACY_PBKDF2_ITERATIONS = 120_000
MAX_ACCEPTED_PBKDF2_ITERATIONS = 2_000_000


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("ascii"), PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def _password_hash_parts(hashed_password: str) -> tuple[int, str, str] | None:
    parts = hashed_password.split("$")
    if len(parts) == 2:
        # Backward-compatible format created before algorithm/iteration metadata existed.
        salt, digest = parts
        return LEGACY_PBKDF2_ITERATIONS, salt, digest
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return None
    try:
        iterations = int(parts[1])
    except ValueError:
        return None
    if not LEGACY_PBKDF2_ITERATIONS <= iterations <= MAX_ACCEPTED_PBKDF2_ITERATIONS:
        return None
    return iterations, parts[2], parts[3]


def verify_password(plain_password: str, hashed_password: str) -> bool:
    parsed = _password_hash_parts(hashed_password)
    if parsed is None:
        return False
    iterations, salt, digest = parsed
    try:
        expected = bytes.fromhex(digest)
        salt_bytes = salt.encode("ascii")
    except (ValueError, UnicodeEncodeError):
        return False
    check = hashlib.pbkdf2_hmac(
        "sha256", plain_password.encode("utf-8"), salt_bytes, iterations
    )
    return secrets.compare_digest(check, expected)


def password_needs_rehash(hashed_password: str) -> bool:
    parsed = _password_hash_parts(hashed_password)
    return parsed is None or parsed[0] < PBKDF2_ITERATIONS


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
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        if not isinstance(payload.get("sub"), str) or not payload["sub"]:
            raise TokenDecodeError("Token subject is missing")
        return payload
    except jwt.PyJWTError as exc:
        raise TokenDecodeError("Invalid or expired token") from exc

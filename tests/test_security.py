"""Tests for security helpers."""

import pytest

from barekat_cell_therapy.core.security import (
    TokenDecodeError,
    create_access_token,
    hash_password,
    verify_access_token,
    verify_password,
)


def test_password_roundtrip():
    hashed = hash_password("secret123")
    assert verify_password("secret123", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("not-a-pbkdf2-hash", "malformed")


def test_jwt_roundtrip():
    token = create_access_token("USR_1", "clinician", "a@b.com")
    payload = verify_access_token(token)
    assert payload["sub"] == "USR_1"
    assert payload["role"] == "clinician"


def test_jwt_rejects_tampered_signature():
    token = create_access_token("USR_1", "clinician", "a@b.com")
    prefix, signature = token.rsplit(".", 1)
    replacement = "A" if signature[0] != "A" else "B"
    with pytest.raises(TokenDecodeError):
        verify_access_token(f"{prefix}.{replacement}{signature[1:]}")



def test_password_hash_is_versioned_and_uses_stronger_iterations():
    import hashlib

    from barekat_cell_therapy.core.security import (
        LEGACY_PBKDF2_ITERATIONS,
        PBKDF2_ITERATIONS,
        password_needs_rehash,
    )

    current = hash_password("strong-password")
    assert current.startswith(f"pbkdf2_sha256${PBKDF2_ITERATIONS}$")
    assert verify_password("strong-password", current)
    assert not password_needs_rehash(current)

    salt = "legacy-salt"
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        b"legacy-password",
        salt.encode("ascii"),
        LEGACY_PBKDF2_ITERATIONS,
    ).hex()
    legacy = f"{salt}${digest}"
    assert verify_password("legacy-password", legacy)
    assert password_needs_rehash(legacy)

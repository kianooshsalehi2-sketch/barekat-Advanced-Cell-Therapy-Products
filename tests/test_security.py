"""Tests for security helpers."""

import hashlib

from barekat_cell_therapy.core.security import (
    LEGACY_PASSWORD_HASH_ITERATIONS,
    PASSWORD_HASH_ITERATIONS,
    PASSWORD_HASH_SCHEME,
    create_access_token,
    hash_password,
    verify_access_token,
    verify_password,
)


def test_password_roundtrip_uses_versioned_hash():
    hashed = hash_password("secret123")
    scheme, iterations, salt, digest = hashed.split("$")
    assert scheme == PASSWORD_HASH_SCHEME
    assert int(iterations) == PASSWORD_HASH_ITERATIONS
    assert salt
    assert len(digest) == 64
    assert verify_password("secret123", hashed)
    assert not verify_password("wrong", hashed)


def test_legacy_password_hash_remains_verifiable():
    salt = "legacy-test-salt"
    digest = hashlib.pbkdf2_hmac(
        "sha256", b"secret123", salt.encode(), LEGACY_PASSWORD_HASH_ITERATIONS
    ).hex()
    assert verify_password("secret123", salt + "$" + digest)
    assert not verify_password("wrong", salt + "$" + digest)


def test_password_verifier_rejects_malformed_or_weak_versioned_hashes():
    assert not verify_password("secret123", "pbkdf2_sha256$120000$salt$abcd")
    assert not verify_password("secret123", "pbkdf2_sha256$600000$salt$not-hex")
    assert not verify_password("secret123", "not-a-valid-hash")


def test_jwt_roundtrip():
    token = create_access_token("USR_1", "clinician", "a@b.com")
    payload = verify_access_token(token)
    assert payload["sub"] == "USR_1"
    assert payload["role"] == "clinician"

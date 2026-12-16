"""Tests for security helpers."""

import hashlib

from barekat_cell_therapy.core.security import (
    LEGACY_PASSWORD_HASH_ITERATIONS,
    PASSWORD_HASH_ITERATIONS,
    PASSWORD_HASH_SCHEME,
    create_access_token,
    hash_password,
    needs_rehash,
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
    assert not needs_rehash(hashed)


def test_legacy_password_hash_remains_verifiable_and_needs_upgrade():
    salt = "legacy-test-salt"
    digest = hashlib.pbkdf2_hmac(
        "sha256", b"secret123", salt.encode(), LEGACY_PASSWORD_HASH_ITERATIONS
    ).hex()
    legacy_hash = salt + "$" + digest
    assert verify_password("secret123", legacy_hash)
    assert not verify_password("wrong", legacy_hash)
    assert needs_rehash(legacy_hash)


def test_old_versioned_hash_is_verified_then_marked_for_upgrade():
    salt = "a" * 32
    digest = hashlib.pbkdf2_hmac("sha256", b"secret123", salt.encode(), 120_000).hex()
    old_versioned_hash = PASSWORD_HASH_SCHEME + "$120000$" + salt + "$" + digest
    assert verify_password("secret123", old_versioned_hash)
    assert needs_rehash(old_versioned_hash)


def test_password_verifier_rejects_malformed_weak_and_oversized_hash_inputs():
    assert not verify_password("secret123", "pbkdf2_sha256$90000$salt$abcd")
    assert not verify_password("secret123", "pbkdf2_sha256$600000$salt$not-hex")
    assert not verify_password("secret123", "not-a-valid-hash")
    assert not verify_password("x" * 513, "salt$" + "0" * 64)
    try:
        hash_password("x" * 513)
    except ValueError:
        pass
    else:
        raise AssertionError("Oversized passwords must be rejected")


def test_jwt_roundtrip():
    token = create_access_token("USR_1", "clinician", "a@b.com")
    payload = verify_access_token(token)
    assert payload["sub"] == "USR_1"
    assert payload["role"] == "clinician"

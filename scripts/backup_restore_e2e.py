#!/usr/bin/env python3
"""Encrypted PostgreSQL and S3 backup/restore smoke test for an isolated staging stack."""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import subprocess
import tempfile
from pathlib import Path

import boto3
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.engine import make_url

from barekat_cell_therapy.core.config import get_settings

COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.staging.yml"]
DB_TABLES = ("patients", "patient_access", "car_designs", "simulations", "production_protocols", "batch_jobs", "users", "audit_logs")
MAX_OBJECTS = 5000


def run(command: list[str], *, input_bytes: bytes | None = None) -> bytes:
    result = subprocess.run(
        command, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
    )
    if result.returncode != 0:
        # Do not echo SQL output, credentials, or patient data from command stderr.
        raise RuntimeError(f"Backup/restore command failed: {Path(command[0]).name} exit={result.returncode}")
    return result.stdout


def _encrypt_file(data: bytes, key: bytes, associated_data: bytes, path: Path) -> None:
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(key).encrypt(nonce, data, associated_data)
    path.write_bytes(nonce + encrypted)


def _decrypt_file(path: Path, key: bytes, associated_data: bytes) -> bytes:
    raw = path.read_bytes()
    if len(raw) < 12 + 16:
        raise ValueError("Encrypted backup object is truncated")
    return AESGCM(key).decrypt(raw[:12], raw[12:], associated_data)


def _pg_count(database: str, table: str, db_user: str) -> int:
    if table not in DB_TABLES:
        raise ValueError("Unknown verification table")
    output = run(COMPOSE + [
        "exec", "-T", "postgres", "psql", "-X", "-A", "-t",
        "-U", db_user, "-d", database, "-c", f"SELECT count(*) FROM {table}",
    ])
    return int(output.decode("ascii").strip())


def verify_postgres_restore(key: bytes, backup_dir: Path, db_name: str, db_user: str) -> dict[str, int]:
    original_counts = {table: _pg_count(db_name, table, db_user) for table in DB_TABLES}
    dump = run(COMPOSE + [
        "exec", "-T", "postgres", "pg_dump", "-U", db_user, "-d", db_name,
        "--format=custom", "--no-owner", "--no-acl",
    ])
    encrypted_dump = backup_dir / "postgres.dump.aesgcm"
    _encrypt_file(dump, key, b"barekat-postgres-backup-v1", encrypted_dump)
    del dump

    restore_db = "barekat_restore_" + secrets.token_hex(4)
    run(COMPOSE + ["exec", "-T", "postgres", "createdb", "-U", db_user, restore_db])
    try:
        restored_dump = _decrypt_file(
            encrypted_dump, key, b"barekat-postgres-backup-v1"
        )
        run(COMPOSE + [
            "exec", "-T", "postgres", "pg_restore", "-U", db_user, "-d", restore_db,
            "--no-owner", "--no-acl", "--exit-on-error",
        ], input_bytes=restored_dump)
        restored_counts = {table: _pg_count(restore_db, table, db_user) for table in DB_TABLES}
        if original_counts != restored_counts:
            raise AssertionError("PostgreSQL backup/restore row counts do not match")
        return restored_counts
    finally:
        run(COMPOSE + ["exec", "-T", "postgres", "dropdb", "--if-exists", "-U", db_user, restore_db])


def verify_s3_restore(key: bytes, backup_dir: Path, endpoint: str, access_key: str,
                      secret_key: str, bucket: str, region: str) -> int:
    client = boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=access_key,
        aws_secret_access_key=secret_key, region_name=region,
    )
    object_keys: list[str] = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        object_keys.extend(item["Key"] for item in page.get("Contents", []))
        if len(object_keys) > MAX_OBJECTS:
            raise RuntimeError("Staging backup check exceeded the configured object-count limit")

    restore_bucket = "barekat-restore-" + secrets.token_hex(5)
    client.create_bucket(Bucket=restore_bucket)
    try:
        for index, object_key in enumerate(object_keys):
            source = client.get_object(Bucket=bucket, Key=object_key)["Body"].read()
            encrypted_path = backup_dir / f"s3-object-{index:05d}.aesgcm"
            context = ("barekat-s3-backup-v1:" + object_key).encode("utf-8")
            _encrypt_file(source, key, context, encrypted_path)
            restored = _decrypt_file(encrypted_path, key, context)
            if hashlib.sha256(source).digest() != hashlib.sha256(restored).digest():
                raise AssertionError("S3 object backup/restore hash mismatch")
            client.put_object(Bucket=restore_bucket, Key=object_key, Body=restored)
            verified = client.get_object(Bucket=restore_bucket, Key=object_key)["Body"].read()
            if hashlib.sha256(source).digest() != hashlib.sha256(verified).digest():
                raise AssertionError("Restored S3 object does not match the source hash")
        return len(object_keys)
    finally:
        restored_keys = [item["Key"] for page in paginator.paginate(Bucket=restore_bucket)
                         for item in page.get("Contents", [])]
        for offset in range(0, len(restored_keys), 1000):
            batch = restored_keys[offset:offset + 1000]
            if batch:
                client.delete_objects(
                    Bucket=restore_bucket,
                    Delete={"Objects": [{"Key": item} for item in batch], "Quiet": True},
                )
        client.delete_bucket(Bucket=restore_bucket)


def main() -> None:
    settings = get_settings()
    encoded_key = os.environ.get("BACKUP_ENCRYPTION_KEY_B64", "")
    try:
        backup_key = base64.b64decode(encoded_key, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY_B64 must contain a Base64-encoded 32-byte key") from exc
    if len(backup_key) != 32:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY_B64 must decode to exactly 32 bytes")

    db_url = make_url(settings.database_url)
    db_name = db_url.database
    db_user = db_url.username
    if not db_name or not db_user:
        raise RuntimeError("DATABASE_URL must identify a database and user")

    endpoint = os.environ.get("S3_ENDPOINT", "http://127.0.0.1:9000")
    access_key = os.environ.get("S3_ACCESS_KEY") or os.environ.get("MINIO_ROOT_USER", "")
    secret_key = os.environ.get("S3_SECRET_KEY") or os.environ.get("MINIO_ROOT_PASSWORD", "")
    if not access_key or not secret_key:
        raise RuntimeError("MinIO credentials are missing from the staging environment")

    with tempfile.TemporaryDirectory(prefix="barekat-backup-restore-") as temp_dir:
        backup_dir = Path(temp_dir)
        counts = verify_postgres_restore(backup_key, backup_dir, db_name, db_user)
        object_count = verify_s3_restore(
            backup_key, backup_dir, endpoint, access_key, secret_key,
            settings.s3_bucket, settings.s3_region,
        )

    print("BACKUP RESTORE E2E PASS")
    print("PostgreSQL restored tables:", ", ".join(f"{key}={value}" for key, value in counts.items()))
    print(f"Encrypted S3 object restore verified: {object_count} objects")


if __name__ == "__main__":
    main()

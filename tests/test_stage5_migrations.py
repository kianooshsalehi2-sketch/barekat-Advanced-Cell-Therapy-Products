"""Migration regression tests for Stage 5 project scoping."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_project_migrations_preserve_legacy_rows_as_unscoped(tmp_path):
    database = tmp_path / "stage5-migration.sqlite3"
    database_url = "sqlite:///" + database.as_posix()
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "development",
            "DATABASE_URL": database_url,
            "AUTH_REQUIRED": "false",
            "AUDIT_LOG_ENABLED": "true",
            "DEBUG": "false",
            "SECRET_KEY": "stage5-migration-test-secret-key-32-bytes",
            "STORAGE_BACKEND": "local",
            "LOCAL_STORAGE_DIR": str(tmp_path / "uploads"),
            "METRICS_ENABLED": "false",
        }
    )

    # Build the schema exactly as it existed immediately before Stage 5.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "003"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "INSERT INTO users (user_id, email, full_name, hashed_password, role, is_active) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("USR_LEGACY", "legacy@cellforge-migration.test", "Legacy", "hashed", "clinician", 1),
        )
        connection.execute(
            "INSERT INTO patients (patient_id, status, hla_profile_json, antigen_expression_json) "
            "VALUES (?, ?, ?, ?)",
            ("PAT_LEGACY", "profiled", "[]", "[]"),
        )
        connection.execute(
            "INSERT INTO car_designs (design_id, patient_id, target_antigen, car_version) "
            "VALUES (?, ?, ?, ?)",
            ("DES_LEGACY", "PAT_LEGACY", "CD19", "CARv1"),
        )
        connection.execute(
            "INSERT INTO simulations (simulation_id, patient_id, design_id, status) "
            "VALUES (?, ?, ?, ?)",
            ("SIM_LEGACY", "PAT_LEGACY", "DES_LEGACY", "completed"),
        )
        connection.execute(
            "INSERT INTO production_protocols (protocol_id, patient_id, design_id) "
            "VALUES (?, ?, ?)",
            ("PRO_LEGACY", "PAT_LEGACY", "DES_LEGACY"),
        )
        connection.execute(
            "INSERT INTO batch_jobs (job_id, job_type, status, total_items, completed_items) "
            "VALUES (?, ?, ?, ?, ?)",
            ("JOB_LEGACY", "simulate", "completed", 1, 1),
        )
        connection.execute(
            "INSERT INTO audit_logs (actor_id, action, resource_type, resource_id, detail_json) "
            "VALUES (?, ?, ?, ?, ?)",
            ("USR_LEGACY", "patient.create", "patient", "PAT_LEGACY", "{}"),
        )
        connection.commit()
    finally:
        connection.close()

    # Apply Project and project_id migrations to a populated v003 database.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    connection = sqlite3.connect(database)
    try:
        expectations = {
            "patients": ("PAT_LEGACY",),
            "car_designs": ("DES_LEGACY",),
            "simulations": ("SIM_LEGACY",),
            "production_protocols": ("PRO_LEGACY",),
            "batch_jobs": ("JOB_LEGACY",),
        }
        key_columns = {
            "patients": "patient_id",
            "car_designs": "design_id",
            "simulations": "simulation_id",
            "production_protocols": "protocol_id",
            "batch_jobs": "job_id",
        }
        for table, (identifier,) in expectations.items():
            row = connection.execute(
                f"SELECT project_id FROM {table} WHERE {key_columns[table]} = ?",
                (identifier,),
            ).fetchone()
            assert row == (None,), f"{table} legacy row was not preserved as unscoped"

        audit = connection.execute(
            "SELECT project_id FROM audit_logs WHERE resource_id = 'PAT_LEGACY'"
        ).fetchone()
        assert audit == (None,)

        patient_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(patients)").fetchall()
        }
        assert "project_id" in patient_columns
        patient_foreign_keys = connection.execute("PRAGMA foreign_key_list(patients)").fetchall()
        assert any(row[2] == "projects" and row[3] == "project_id" for row in patient_foreign_keys)

        assert connection.execute("SELECT COUNT(*) FROM projects").fetchone() == (0,)
    finally:
        connection.close()

"""Migration regression tests for Stage 5 project scoping."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_project_and_phi_migrations_preserve_and_encrypt_legacy_rows_as_unscoped(tmp_path, monkeypatch):
    database = tmp_path / "stage5-migration.sqlite3"
    database_url = "sqlite:///" + database.as_posix()
    env = os.environ.copy()
    secret_key = "stage5-migration-test-secret-key-32-bytes"
    monkeypatch.setenv("SECRET_KEY", secret_key)
    from barekat_cell_therapy.core.config import get_settings
    from barekat_cell_therapy.core.phi import _load_keyring

    get_settings.cache_clear()
    _load_keyring.cache_clear()
    env.update(
        {
            "APP_ENV": "development",
            "DATABASE_URL": database_url,
            "AUTH_REQUIRED": "false",
            "AUDIT_LOG_ENABLED": "true",
            "DEBUG": "false",
            "SECRET_KEY": secret_key,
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
            "car_designs": "design_id",
            "simulations": "simulation_id",
            "production_protocols": "protocol_id",
            "batch_jobs": "job_id",
        }
        patient_scope = connection.execute(
            "SELECT project_id FROM patients WHERE patient_id_hash IS NOT NULL"
        ).fetchone()
        assert patient_scope == (None,), "patients legacy row was not preserved as unscoped"
        for table, (identifier,) in expectations.items():
            if table == "patients":
                continue
            row = connection.execute(
                f"SELECT project_id FROM {table} WHERE {key_columns[table]} = ?",
                (identifier,),
            ).fetchone()
            assert row == (None,), f"{table} legacy row was not preserved as unscoped"

        audit = connection.execute(
            "SELECT project_id, resource_id, detail_json FROM audit_logs "
            "WHERE resource_type = 'patient'"
        ).fetchone()
        assert audit is not None and audit[0] is None
        assert audit[1] != "PAT_LEGACY" and len(audit[1]) == 64
        assert audit[2].startswith("CFPHI1:")

        encrypted_patient = connection.execute(
            "SELECT patient_id, patient_id_hash, hla_profile_json FROM patients"
        ).fetchone()
        assert encrypted_patient[0].startswith("CFPHI1:")
        assert len(encrypted_patient[1]) == 64
        assert encrypted_patient[2].startswith("CFPHI1:")
        from barekat_cell_therapy.core.phi import decrypt_value
        assert decrypt_value(encrypted_patient[0], "patients.patient_id") == "PAT_LEGACY"
        assert decrypt_value(encrypted_patient[2], "patients.hla_profile_json") == "[]"
        for table, context in (
            ("car_designs", "car_designs.patient_id"),
            ("simulations", "simulations.patient_id"),
            ("production_protocols", "production_protocols.patient_id"),
        ):
            row = connection.execute(
                f"SELECT patient_id, patient_id_hash FROM {table}"
            ).fetchone()
            assert row[0].startswith("CFPHI1:")
            assert len(row[1]) == 64
            assert decrypt_value(row[0], context) == "PAT_LEGACY"

        patient_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(patients)").fetchall()
        }
        assert "project_id" in patient_columns
        patient_foreign_keys = connection.execute("PRAGMA foreign_key_list(patients)").fetchall()
        assert any(row[2] == "projects" and row[3] == "project_id" for row in patient_foreign_keys)

        assert connection.execute("SELECT COUNT(*) FROM projects").fetchone() == (0,)
        state = connection.execute(
            "SELECT database_verified_at, objects_verified_at FROM phi_encryption_migration_state WHERE id = 1"
        ).fetchone()
        assert state is not None and state[0] is not None and state[1] is None
    finally:
        connection.close()

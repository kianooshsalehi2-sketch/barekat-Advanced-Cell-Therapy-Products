"""Historical audit identifier pseudonymization migration tests."""
import hashlib
import hmac
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "007_hash_patient_audit_resource_ids.py"
)


def test_historical_patient_audit_resource_ids_are_keyed():
    from barekat_cell_therapy.core import config

    secret = "stage-one-migration-test-secret-with-high-entropy"
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(secret_key=secret))
    engine = create_engine("sqlite://")
    raw_reference = "legacy-patient-12345"
    hex_shaped_legacy_reference = "a" * 64
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE audit_logs (id INTEGER PRIMARY KEY, resource_type VARCHAR(64), resource_id VARCHAR(64))"
        ))
        connection.execute(
            text("INSERT INTO audit_logs (id, resource_type, resource_id) VALUES (1, 'patient', :value)"),
            {"value": raw_reference},
        )
        connection.execute(
            text("INSERT INTO audit_logs (id, resource_type, resource_id) VALUES (2, 'patient', :value)"),
            {"value": hex_shaped_legacy_reference},
        )
        connection.execute(text(
            "INSERT INTO audit_logs (id, resource_type, resource_id) VALUES (3, 'simulation', 'SIM_123')"
        ))

        context = MigrationContext.configure(connection)
        with Operations.context(context):
            runpy.run_path(str(MIGRATION))["upgrade"]()

        values = connection.execute(
            text("SELECT id, resource_id FROM audit_logs ORDER BY id")
        ).all()
        key = secret.encode("utf-8")
        expected_first = hmac.new(
            key, b"cellforge:audit:patient:v1:" + raw_reference.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        expected_hex = hmac.new(
            key,
            b"cellforge:audit:patient:v1:" + hex_shaped_legacy_reference.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        assert values[0].resource_id == expected_first
        assert values[1].resource_id == expected_hex
        assert values[2].resource_id == "SIM_123"
    engine.dispose()
    monkeypatch.undo()

"""Encrypt PHI-bearing database fields and create keyed patient lookup indexes.

Revision ID: 007
Revises: 006

This migration is intentionally irreversible: downgrade must never restore plaintext.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from alembic import op

from barekat_cell_therapy.core.phi import blind_index, encrypt_value, get_phi_keyring

revision: str = "007"
down_revision: str | None = "006"
branch_labels = None
depends_on = None

_ID_TABLES = ("patients", "car_designs", "simulations", "production_protocols")

_COLUMN_CHANGES: dict[str, list[tuple[str, sa.types.TypeEngine[Any]]]] = {
    "patients": [
        ("patient_id", sa.String(1024)),
        ("best_target_antigen", sa.String(1024)),
    ],
    "car_designs": [
        ("patient_id", sa.String(1024)),
        ("target_antigen", sa.String(1024)),
        ("scfv_affinity", sa.Text()),
        ("costimulatory_domains", sa.String(1024)),
    ],
    "simulations": [
        ("patient_id", sa.String(1024)),
        ("response_probability", sa.Text()),
        ("predicted_response", sa.Text()),
        ("crs_grade", sa.Text()),
        ("neurotoxicity_risk", sa.Text()),
        ("efficacy_score", sa.Text()),
        ("safety_score", sa.Text()),
    ],
    "production_protocols": [
        ("patient_id", sa.String(1024)),
        ("vector_type", sa.String(1024)),
        ("transduction_efficiency", sa.Text()),
        ("target_cell_dose", sa.Text()),
    ],
}

_TEXT_FIELDS: dict[str, list[str]] = {
    "patients": ["hla_profile_json", "antigen_expression_json"],
    "car_designs": ["design_json"],
    "simulations": ["longitudinal_json", "explanation_json"],
    "production_protocols": ["protocol_json"],
    "batch_jobs": ["results_json"],
    "audit_logs": ["detail_json"],
}

_JSON_VALUE_FIELDS: dict[str, list[str]] = {
    "car_designs": ["scfv_affinity"],
    "simulations": [
        "response_probability", "predicted_response", "crs_grade",
        "neurotoxicity_risk", "efficacy_score", "safety_score",
    ],
    "production_protocols": ["transduction_efficiency", "target_cell_dose"],
}

_STRING_VALUE_FIELDS: dict[str, list[str]] = {
    "patients": ["best_target_antigen"],
    "car_designs": ["target_antigen", "costimulatory_domains"],
    "production_protocols": ["vector_type"],
}


def _json_text(value: Any) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            pass
    if isinstance(value, Decimal):
        value = float(value)
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _encrypt_existing_column(
    bind: sa.Connection,
    table: str,
    column: str,
    context: str,
    *,
    as_json: bool = False,
) -> None:
    rows = bind.execute(
        sa.text(f'SELECT id, "{column}" AS value FROM "{table}"')
    ).mappings()
    for row in rows:
        value = row["value"]
        if value is None:
            continue
        if isinstance(value, str) and value.startswith("CFPHI1:"):
            # A re-run must never encrypt an already encrypted envelope again.
            from barekat_cell_therapy.core.phi import decrypt_value
            decrypt_value(value, context)
            encrypted = value
        else:
            plain = _json_text(value) if as_json else str(value)
            encrypted = encrypt_value(plain, context)
        bind.execute(
            sa.text(f'UPDATE "{table}" SET "{column}" = :value WHERE id = :id'),
            {"value": encrypted, "id": row["id"]},
        )


def upgrade() -> None:
    bind = op.get_bind()

    # Ciphertext is longer than source patient identifiers; expand columns and add blind indexes.
    for table in _ID_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("patient_id_hash", sa.String(64), nullable=True))
            batch.alter_column(
                "patient_id",
                existing_type=sa.String(64),
                type_=sa.String(1024),
                existing_nullable=False,
            )
    for table, columns in _COLUMN_CHANGES.items():
        changes = [pair for pair in columns if pair[0] != "patient_id"]
        if not changes:
            continue
        with op.batch_alter_table(table) as batch:
            for column, new_type in changes:
                # The declared old type mirrors the pre-encryption schema.
                old_type: sa.types.TypeEngine[Any] = (
                    sa.Float() if column in {
                        "scfv_affinity", "response_probability", "neurotoxicity_risk",
                        "efficacy_score", "safety_score", "transduction_efficiency",
                        "target_cell_dose",
                    } else
                    sa.Boolean() if column == "predicted_response" else
                    sa.Integer() if column == "crs_grade" else
                    sa.String(128) if column == "costimulatory_domains" else
                    sa.String(32) if column in {"target_antigen", "vector_type"} else
                    sa.String(32)
                )
                batch.alter_column(
                    column,
                    existing_type=old_type,
                    type_=new_type,
                    existing_nullable=column in {
                        "scfv_affinity", "costimulatory_domains", "response_probability",
                        "predicted_response", "crs_grade", "neurotoxicity_risk",
                        "efficacy_score", "safety_score", "transduction_efficiency",
                        "target_cell_dose",
                    },
                )

    # Encrypt identifier fields and build keyed equality indexes from the same raw IDs.
    for table in _ID_TABLES:
        context = f"{table}.patient_id"
        rows = bind.execute(
            sa.text(f'SELECT id, patient_id FROM "{table}"')
        ).mappings()
        for row in rows:
            raw_id = row["patient_id"]
            if raw_id is None:
                raise RuntimeError(f"Null patient_id found in {table} during PHI migration")
            if isinstance(raw_id, str) and raw_id.startswith("CFPHI1:"):
                from barekat_cell_therapy.core.phi import decrypt_value
                raw_id = decrypt_value(raw_id, context)
            encrypted = encrypt_value(str(raw_id), context)
            hashed = blind_index(str(raw_id), context)
            bind.execute(
                sa.text(
                    f'UPDATE "{table}" SET patient_id = :encrypted, '
                    "patient_id_hash = :hashed WHERE id = :id"
                ),
                {"encrypted": encrypted, "hashed": hashed, "id": row["id"]},
            )

    # Encrypt patient-specific values, including numeric/boolean outcome and toxicity fields.
    for table, columns in _STRING_VALUE_FIELDS.items():
        for column in columns:
            _encrypt_existing_column(
                bind, table, column, f"{table}.{column}", as_json=False
            )
    for table, columns in _JSON_VALUE_FIELDS.items():
        for column in columns:
            _encrypt_existing_column(
                bind, table, column, f"{table}.{column}", as_json=True
            )
    for table, columns in _TEXT_FIELDS.items():
        for column in columns:
            _encrypt_existing_column(
                bind, table, column, f"{table}.{column}", as_json=False
            )

    # Patient IDs in historical audit references are replaced with a keyed, non-reversible token.
    patient_audit_rows = bind.execute(
        sa.text(
            "SELECT id, resource_id FROM audit_logs "
            "WHERE resource_type = 'patient' AND resource_id IS NOT NULL"
        )
    ).mappings()
    for row in patient_audit_rows:
        resource_id = row["resource_id"]
        hashed = blind_index(str(resource_id), "audit_logs.resource_id")
        bind.execute(
            sa.text("UPDATE audit_logs SET resource_id = :value WHERE id = :id"),
            {"value": hashed, "id": row["id"]},
        )

    for table in _ID_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.alter_column(
                "patient_id_hash",
                existing_type=sa.String(64),
                nullable=False,
            )

    for table in _ID_TABLES:
        op.create_index(
            f"ix_{table}_patient_id_hash",
            table,
            ["patient_id_hash"],
            unique=(table == "patients"),
        )

    op.create_table(
        "phi_encryption_migration_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("database_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("objects_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("objects_verified_count", sa.Integer(), nullable=True),
        sa.Column("active_key_id", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.bulk_insert(
        sa.table(
            "phi_encryption_migration_state",
            sa.column("id", sa.Integer()),
            sa.column("database_verified_at", sa.DateTime(timezone=True)),
            sa.column("objects_verified_at", sa.DateTime(timezone=True)),
            sa.column("objects_verified_count", sa.Integer()),
            sa.column("active_key_id", sa.String(64)),
        ),
        [{
            "id": 1,
            "database_verified_at": datetime.now(timezone.utc),
            "objects_verified_at": None,
            "objects_verified_count": None,
            "active_key_id": get_phi_keyring().active_key_id,
        }],
    )


def downgrade() -> None:
    raise RuntimeError(
        "PHI encryption migration 007 is intentionally irreversible; restore a verified backup instead."
    )

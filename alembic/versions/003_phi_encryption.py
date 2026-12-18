"""Encrypt clinical and patient-associated database fields at application level.

Revision ID: 003_phi_encryption
Revises: 002
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003_phi_encryption"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# table -> (column, former SQL type, PostgreSQL expression used for text conversion)
_COLUMNS = {
    "patients": [
        ("hla_profile_json", sa.Text(), "hla_profile_json::text", "patients.hla_profile_json", "text"),
        ("antigen_expression_json", sa.Text(), "antigen_expression_json::text", "patients.antigen_expression_json", "text"),
        ("best_target_antigen", sa.String(32), "best_target_antigen::text", "patients.best_target_antigen", "text"),
    ],
    "car_designs": [
        ("target_antigen", sa.String(32), "target_antigen::text", "car_designs.target_antigen", "text"),
        ("scfv_affinity", sa.Float(), "scfv_affinity::text", "car_designs.scfv_affinity", "float"),
        ("costimulatory_domains", sa.String(128), "costimulatory_domains::text", "car_designs.costimulatory_domains", "text"),
        ("design_json", sa.Text(), "design_json::text", "car_designs.design_json", "text"),
    ],
    "simulations": [
        ("response_probability", sa.Float(), "response_probability::text", "simulations.response_probability", "float"),
        ("predicted_response", sa.Boolean(), "CASE WHEN predicted_response IS NULL THEN NULL WHEN predicted_response THEN '1' ELSE '0' END", "simulations.predicted_response", "bool"),
        ("crs_grade", sa.Integer(), "crs_grade::text", "simulations.crs_grade", "int"),
        ("neurotoxicity_risk", sa.Float(), "neurotoxicity_risk::text", "simulations.neurotoxicity_risk", "float"),
        ("efficacy_score", sa.Float(), "efficacy_score::text", "simulations.efficacy_score", "float"),
        ("safety_score", sa.Float(), "safety_score::text", "simulations.safety_score", "float"),
        ("longitudinal_json", sa.Text(), "longitudinal_json::text", "simulations.longitudinal_json", "text"),
        ("explanation_json", sa.Text(), "explanation_json::text", "simulations.explanation_json", "text"),
    ],
    "production_protocols": [
        ("vector_type", sa.String(32), "vector_type::text", "production_protocols.vector_type", "text"),
        ("transduction_efficiency", sa.Float(), "transduction_efficiency::text", "production_protocols.transduction_efficiency", "float"),
        ("target_cell_dose", sa.Float(), "target_cell_dose::text", "production_protocols.target_cell_dose", "float"),
        ("protocol_json", sa.Text(), "protocol_json::text", "production_protocols.protocol_json", "text"),
    ],
    "batch_jobs": [
        ("results_json", sa.Text(), "results_json::text", "batch_jobs.results_json", "text"),
    ],
}


def _alter_to_text(table: str, column: str, old_type: sa.types.TypeEngine, using: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            table,
            column,
            existing_type=old_type,
            type_=sa.Text(),
            postgresql_using=using,
        )
    elif bind.dialect.name == "sqlite":
        with op.batch_alter_table(table) as batch:
            batch.alter_column(column, existing_type=old_type, type_=sa.Text())
    else:
        raise RuntimeError(
            f"PHI encryption migration is not validated for database dialect {bind.dialect.name}"
        )


def _encrypt_existing_values() -> None:
    from barekat_cell_therapy.core.config import get_settings
    from barekat_cell_therapy.core.encryption import encrypt_text, is_encrypted, decrypt_text

    settings = get_settings()
    if not settings.phi_encryption_enabled:
        if settings.app_env in {"staging", "production"}:
            raise RuntimeError("PHI encryption must be enabled before the production migration")
        return

    bind = op.get_bind()
    for table, columns in _COLUMNS.items():
        for column, _old_type, _using, context, value_kind in columns:
            rows = bind.execute(
                sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")
            ).fetchall()
            for row_id, value in rows:
                if is_encrypted(value):
                    # Validate context and key availability; never silently accept foreign ciphertext.
                    decrypt_text(value, context)
                    continue
                if value_kind == "bool":
                    value = "1" if value in (True, 1, "1", "true", "True") else "0"
                encrypted = encrypt_text(str(value), context)
                bind.execute(
                    sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :row_id"),
                    {"value": encrypted, "row_id": row_id},
                )


def _decrypt_for_downgrade() -> None:
    from barekat_cell_therapy.core.config import get_settings
    from barekat_cell_therapy.core.encryption import decrypt_text, is_encrypted

    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise RuntimeError(
            "Cannot downgrade encrypted PHI without the active and historical PHI keyring"
        )
    bind = op.get_bind()
    for table, columns in _COLUMNS.items():
        for column, _old_type, _using, context, _kind in columns:
            rows = bind.execute(
                sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")
            ).fetchall()
            for row_id, value in rows:
                if is_encrypted(value):
                    plaintext = decrypt_text(value, context)
                    bind.execute(
                        sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :row_id"),
                        {"value": plaintext, "row_id": row_id},
                    )


def _drop_vector_type_server_default() -> None:
    """Prevent PostgreSQL/SQLite from inserting plaintext defaults into encrypted columns."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "production_protocols",
            "vector_type",
            existing_type=sa.String(32),
            server_default=None,
            existing_server_default="lentiviral",
        )
    elif bind.dialect.name == "sqlite":
        with op.batch_alter_table("production_protocols") as batch:
            batch.alter_column(
                "vector_type",
                existing_type=sa.String(32),
                server_default=None,
                existing_server_default="lentiviral",
            )


def _restore_vector_type_server_default() -> None:
    """Restore the pre-encryption DB default only after converting values back to plaintext."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "production_protocols",
            "vector_type",
            existing_type=sa.Text(),
            server_default="lentiviral",
        )
    elif bind.dialect.name == "sqlite":
        with op.batch_alter_table("production_protocols") as batch:
            batch.alter_column(
                "vector_type",
                existing_type=sa.Text(),
                server_default="lentiviral",
            )


def upgrade() -> None:
    _drop_vector_type_server_default()
    for table, columns in _COLUMNS.items():
        for column, old_type, using, _context, _kind in columns:
            if not isinstance(old_type, sa.Text):
                _alter_to_text(table, column, old_type, using)
    _encrypt_existing_values()


def downgrade() -> None:
    _decrypt_for_downgrade()
    bind = op.get_bind()
    for table, columns in _COLUMNS.items():
        for column, old_type, _using, _context, _kind in columns:
            if bind.dialect.name == "postgresql":
                cast_type = {
                    "float": "double precision",
                    "int": "integer",
                    "bool": "boolean",
                    "text": "text",
                }[_kind]
                op.alter_column(
                    table,
                    column,
                    existing_type=sa.Text(),
                    type_=old_type,
                    postgresql_using=f"{column}::{cast_type}",
                )
            elif bind.dialect.name == "sqlite":
                with op.batch_alter_table(table) as batch:
                    batch.alter_column(column, existing_type=sa.Text(), type_=old_type)
            else:
                raise RuntimeError(
                    f"PHI encryption downgrade is not validated for {bind.dialect.name}"
                )
    _restore_vector_type_server_default()

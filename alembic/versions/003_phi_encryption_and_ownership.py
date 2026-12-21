"""Encrypt existing clinical database fields and add resource-owner metadata.

Revision ID: 003
Revises: 002
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.crypto import decrypt_db_text, encrypt_db_text, is_encrypted_db_text

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PROTECTED_COLUMNS = {
    "patients": (
        "hla_profile_json",
        "antigen_expression_json",
        "best_target_antigen",
    ),
    "car_designs": (
        "target_antigen",
        "car_version",
        "scfv_affinity",
        "costimulatory_domains",
        "design_json",
    ),
    "simulations": (
        "response_probability",
        "predicted_response",
        "crs_grade",
        "neurotoxicity_risk",
        "efficacy_score",
        "safety_score",
        "longitudinal_json",
        "explanation_json",
    ),
    "production_protocols": (
        "vector_type",
        "transduction_efficiency",
        "target_cell_dose",
        "protocol_json",
    ),
    "batch_jobs": ("results_json",),
}


def _encrypt_existing_columns() -> None:
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise RuntimeError(
            "Migration 003 requires PHI_ENCRYPTION_ENABLED=true and a valid AES-256 keyring"
        )

    connection = op.get_bind()
    for table, columns in PROTECTED_COLUMNS.items():
        for column in columns:
            rows = connection.execute(
                sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")
            ).all()
            for row_id, value in rows:
                raw_value = str(value)
                if is_encrypted_db_text(raw_value):
                    if settings.phi_key_provider == "aws-kms" and raw_value.startswith("CFDB1|"):
                        raw_value = decrypt_db_text(raw_value)
                    else:
                        continue
                connection.execute(
                    sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :row_id"),
                    {"value": encrypt_db_text(raw_value), "row_id": row_id},
                )


def upgrade() -> None:
    settings = get_settings()
    if not settings.phi_encryption_enabled:
        raise RuntimeError(
            "Set PHI_ENCRYPTION_ENABLED=true and configure PHI_ENCRYPTION_KEYS before migration"
        )

    # AES-GCM envelopes are text. Expand scalar columns without changing their logical values.
    for table, column, old_type in [
        ("patients", "best_target_antigen", sa.String(32)),
        ("car_designs", "target_antigen", sa.String(32)),
        ("car_designs", "car_version", sa.String(16)),
        ("car_designs", "scfv_affinity", sa.Float()),
        ("car_designs", "costimulatory_domains", sa.String(128)),
        ("simulations", "response_probability", sa.Float()),
        ("simulations", "predicted_response", sa.Boolean()),
        ("simulations", "crs_grade", sa.Integer()),
        ("simulations", "neurotoxicity_risk", sa.Float()),
        ("simulations", "efficacy_score", sa.Float()),
        ("simulations", "safety_score", sa.Float()),
        ("production_protocols", "vector_type", sa.String(32)),
        ("production_protocols", "transduction_efficiency", sa.Float()),
        ("production_protocols", "target_cell_dose", sa.Float()),
    ]:
        op.alter_column(table, column, existing_type=old_type, type_=sa.Text())

    op.add_column("patients", sa.Column("created_by_user_id", sa.String(64), nullable=True))
    op.create_index("ix_patients_created_by_user_id", "patients", ["created_by_user_id"])
    op.create_foreign_key(
        "fk_patients_created_by_user_id_users",
        "patients",
        "users",
        ["created_by_user_id"],
        ["user_id"],
        ondelete="SET NULL",
    )

    op.add_column("batch_jobs", sa.Column("created_by_user_id", sa.String(64), nullable=True))
    op.create_index("ix_batch_jobs_created_by_user_id", "batch_jobs", ["created_by_user_id"])
    op.create_foreign_key(
        "fk_batch_jobs_created_by_user_id_users",
        "batch_jobs",
        "users",
        ["created_by_user_id"],
        ["user_id"],
        ondelete="SET NULL",
    )

    _encrypt_existing_columns()


def downgrade() -> None:
    raise RuntimeError(
        "Downgrade blocked: encrypted clinical fields must not be converted back to plaintext "
        "automatically. Use a verified backup and an independently reviewed recovery procedure."
    )

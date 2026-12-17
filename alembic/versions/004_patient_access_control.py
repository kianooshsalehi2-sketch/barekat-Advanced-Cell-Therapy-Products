"""Add explicit patient-to-user access grants.

Revision ID: 004_patient_access
Revises: 003_phi_encryption
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "004_patient_access"
down_revision: Union[str, None] = "003_phi_encryption"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "patient_access",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("patient_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("permission", sa.String(16), nullable=False, server_default="read"),
        sa.Column("granted_by", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.patient_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("patient_id", "user_id", name="uq_patient_access_patient_user"),
        sa.CheckConstraint(
            "permission IN ('read', 'manage')",
            name="ck_patient_access_permission",
        ),
    )
    op.create_index("ix_patient_access_patient_id", "patient_access", ["patient_id"])
    op.create_index("ix_patient_access_user_id", "patient_access", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_patient_access_user_id", table_name="patient_access")
    op.drop_index("ix_patient_access_patient_id", table_name="patient_access")
    op.drop_table("patient_access")

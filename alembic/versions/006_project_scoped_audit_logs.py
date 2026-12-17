"""Scope audit events to research projects without losing global admin events.

Revision ID: 006
Revises: 005
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch:
        batch.add_column(sa.Column("project_id", sa.String(64), nullable=True))
        batch.create_foreign_key(
            "fk_audit_logs_project_id_projects",
            "projects",
            ["project_id"],
            ["project_id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_audit_logs_project_id", ["project_id"])


def downgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch:
        batch.drop_index("ix_audit_logs_project_id")
        batch.drop_constraint("fk_audit_logs_project_id_projects", type_="foreignkey")
        batch.drop_column("project_id")

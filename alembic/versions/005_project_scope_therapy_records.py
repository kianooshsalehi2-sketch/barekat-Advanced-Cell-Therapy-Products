"""Attach patient and therapy artifacts to a research project.

Revision ID: 005
Revises: 004

Existing rows remain unscoped (NULL) and are intentionally inaccessible through
project-scoped APIs until explicitly reviewed and migrated by an administrator.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("patients", "car_designs", "simulations", "production_protocols", "batch_jobs"):
        op.add_column(table, sa.Column("project_id", sa.String(64), nullable=True))
        op.create_foreign_key(
            f"fk_{table}_project_id_projects",
            table,
            "projects",
            ["project_id"],
            ["project_id"],
            ondelete="RESTRICT",
        )
        op.create_index(f"ix_{table}_project_id", table, ["project_id"])


def downgrade() -> None:
    for table in reversed(("patients", "car_designs", "simulations", "production_protocols", "batch_jobs")):
        op.drop_index(f"ix_{table}_project_id", table_name=table)
        op.drop_constraint(f"fk_{table}_project_id_projects", table, type_="foreignkey")
        op.drop_column(table, "project_id")

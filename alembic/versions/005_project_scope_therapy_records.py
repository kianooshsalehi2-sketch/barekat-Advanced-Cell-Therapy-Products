"""Attach patient and therapy artifacts to a research project.

Revision ID: 005
Revises: 004

Existing rows remain unscoped (NULL) and are intentionally inaccessible through
authenticated project-scoped APIs until explicitly reviewed and migrated.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("patients", "car_designs", "simulations", "production_protocols", "batch_jobs")


def upgrade() -> None:
    for table in _TABLES:
        # Batch mode safely rebuilds SQLite tables for the E2E/migration suite,
        # while retaining normal ALTER TABLE behaviour on PostgreSQL.
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("project_id", sa.String(64), nullable=True))
            batch.create_foreign_key(
                f"fk_{table}_project_id_projects",
                "projects",
                ["project_id"],
                ["project_id"],
                ondelete="RESTRICT",
            )
            batch.create_index(f"ix_{table}_project_id", ["project_id"])


def downgrade() -> None:
    for table in reversed(_TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f"ix_{table}_project_id")
            batch.drop_constraint(f"fk_{table}_project_id_projects", type_="foreignkey")
            batch.drop_column("project_id")
